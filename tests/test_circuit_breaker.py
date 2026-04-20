#!/usr/bin/env python3
"""
Comprehensive tests for CircuitBreakerManager module.

Tests cover:
- BreakerType enum
- BreakerState enum
- BreakerTrip dataclass
- CircuitBreakerState dataclass
- CircuitBreakerManager class
- TypedDicts (PositionDict, CheckResult, etc.)
- Daily loss circuit breaker: trip and auto-reset
- Weekly loss circuit breaker: trip and auto-reset
- Max drawdown: permanent halt and manual reset
- VIX threshold: halt and recovery
- Portfolio heat: calculation, halt, and recovery
- Multiple breakers tripping simultaneously
- State persistence: save/load via safe_write_json/safe_read_json
- Edge cases: exactly at threshold, just below, just above
- Daily/weekly reset logic (_check_reset)
- get_status comprehensive checks
- _get_next_daily_reset / _get_next_weekly_reset
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import Mock

import pytest

from src.risk.circuit_breaker import (
    BreakerState,
    BreakerTrip,
    BreakerType,
    CircuitBreakerManager,
    CircuitBreakerState,
)

# ============================================================================
# Mock Configuration
# ============================================================================


@dataclass
class MockCircuitBreakerConfig:
    """Mock circuit breaker configuration for testing."""

    enabled: bool = True
    daily_loss_pct: float = 2.0
    weekly_loss_pct: float = 5.0
    max_drawdown_pct: float = 10.0
    vix_halt_level: float = 35.0
    portfolio_heat_max_pct: float = 6.0
    daily_reset_hour_utc: int = 14
    weekly_reset_day: int = 0  # Monday
    persist_state: bool = False
    check_daily_loss: bool = False  # Disabled by default
    check_weekly_loss: bool = False  # Disabled by default
    check_max_drawdown: bool = False  # Disabled by default
    check_vix: bool = True
    check_heat: bool = True


# ============================================================================
# Fixtures
# ============================================================================


@pytest.fixture(autouse=True)
def _isolate_breakers_store(tmp_path, monkeypatch):
    """Redirect circuit_breaker StateStore to tmp_path for test isolation.

    Circuit breaker state was migrated from data/circuit_breaker_state.json
    (direct filesystem) to StateStore (data/state/breakers/<stem>.json).
    Without this fixture every test would read/write production state.
    """
    from src.persistence.store import StateStore

    monkeypatch.setattr(
        "src.risk.circuit_breaker._BREAKERS_STORE",
        StateStore(tmp_path / "state"),
    )


def _store_path(tmp_path: Path, state_file: Path) -> Path:
    """Resolve the StateStore-backed file that backs ``state_file``.

    CircuitBreakerManager derives the StateStore key from
    ``state_file.stem``, so the persisted file lives at
    ``tmp_path/state/breakers/<stem>.json`` under the test fixture.
    """
    return tmp_path / "state" / "breakers" / f"{state_file.stem}.json"


@pytest.fixture
def config():
    """Create a mock configuration."""
    return MockCircuitBreakerConfig()


@pytest.fixture
def all_checks_config():
    """Config with ALL checks enabled."""
    return MockCircuitBreakerConfig(
        check_daily_loss=True,
        check_weekly_loss=True,
        check_max_drawdown=True,
        check_vix=True,
        check_heat=True,
    )


@pytest.fixture
def manager(config):
    """Create a CircuitBreakerManager instance."""
    return CircuitBreakerManager(config=config, initial_capital=10000.0)


@pytest.fixture
def all_checks_manager(all_checks_config):
    """Create a CircuitBreakerManager with ALL checks enabled."""
    return CircuitBreakerManager(config=all_checks_config, initial_capital=10000.0)


# ============================================================================
# BreakerType Tests
# ============================================================================


class TestBreakerType:
    """Tests for BreakerType enum."""

    def test_daily_loss_value(self):
        assert BreakerType.DAILY_LOSS.value == "daily_loss"

    def test_weekly_loss_value(self):
        assert BreakerType.WEEKLY_LOSS.value == "weekly_loss"

    def test_max_drawdown_value(self):
        assert BreakerType.MAX_DRAWDOWN.value == "max_drawdown"

    def test_vix_halt_value(self):
        assert BreakerType.VIX_HALT.value == "vix_halt"

    def test_portfolio_heat_value(self):
        assert BreakerType.PORTFOLIO_HEAT.value == "portfolio_heat"

    def test_enum_count(self):
        """Exactly 5 breaker types (adding one requires updating tests)."""
        assert len(BreakerType) == 5


# ============================================================================
# BreakerState Tests
# ============================================================================


class TestBreakerState:
    """Tests for BreakerState enum."""

    def test_ok_value(self):
        assert BreakerState.OK.value == "ok"

    def test_tripped_value(self):
        assert BreakerState.TRIPPED.value == "tripped"

    def test_enum_count(self):
        assert len(BreakerState) == 2


# ============================================================================
# BreakerTrip Tests
# ============================================================================


class TestBreakerTrip:
    """Tests for BreakerTrip dataclass."""

    def test_create_trip(self):
        trip = BreakerTrip(
            breaker_type=BreakerType.DAILY_LOSS,
            value=2.5,
            threshold=2.0,
            timestamp=datetime.now(tz=UTC),
            message="Daily loss exceeded",
        )
        assert trip.breaker_type == BreakerType.DAILY_LOSS
        assert trip.value == 2.5
        assert trip.threshold == 2.0
        assert trip.message == "Daily loss exceeded"
        assert trip.resume_time is None

    def test_create_trip_with_resume_time(self):
        now = datetime.now(tz=UTC)
        resume = now + timedelta(hours=1)
        trip = BreakerTrip(
            breaker_type=BreakerType.VIX_HALT,
            value=40.0,
            threshold=35.0,
            timestamp=now,
            message="VIX halt",
            resume_time=resume,
        )
        assert trip.resume_time == resume


# ============================================================================
# CircuitBreakerState Tests
# ============================================================================


class TestCircuitBreakerState:
    """Tests for CircuitBreakerState dataclass."""

    def test_default_state(self):
        state = CircuitBreakerState()
        assert state.day_start_equity == 0.0
        assert state.week_start_equity == 0.0
        assert state.peak_equity == 0.0
        assert state.day_start_timestamp is None
        assert state.week_start_timestamp is None
        assert state.halted_until is None
        assert state.halt_reason == ""
        assert state.halt_breaker is None
        assert state.trip_history == []

    def test_state_with_values(self):
        now = datetime.now(tz=UTC)
        state = CircuitBreakerState(
            day_start_equity=10000.0,
            week_start_equity=10000.0,
            peak_equity=10500.0,
            day_start_timestamp=now,
            week_start_timestamp=now,
        )
        assert state.day_start_equity == 10000.0
        assert state.peak_equity == 10500.0


# ============================================================================
# CircuitBreakerManager Tests
# ============================================================================


class TestCircuitBreakerManager:
    """Tests for CircuitBreakerManager class."""

    # Initialization tests

    def test_init_basic(self, config):
        """Initial capital populates day/week/peak equity."""
        manager = CircuitBreakerManager(config=config, initial_capital=10000.0)

        assert manager.config == config
        assert manager.state.day_start_equity == 10000.0
        assert manager.state.week_start_equity == 10000.0
        assert manager.state.peak_equity == 10000.0

    def test_init_with_state_file(self, config):
        """State file path stored for persistence."""
        with TemporaryDirectory() as tmpdir:
            state_file = Path(tmpdir) / "circuit_breaker_state.json"
            config.persist_state = True

            manager = CircuitBreakerManager(
                config=config, initial_capital=10000.0, state_file=state_file
            )

            assert manager.state_file == state_file

    def test_init_with_callback(self, config):
        """Trip callback stored for notification."""
        callback = Mock()
        manager = CircuitBreakerManager(config=config, initial_capital=10000.0, on_trip=callback)

        assert manager.on_trip == callback

    def test_init_disabled(self, config):
        """Disabled circuit breaker -> always allows trading."""
        config.enabled = False
        manager = CircuitBreakerManager(config=config, initial_capital=10000.0)

        can_trade, reason = manager.check_all(
            equity=5000.0,
            vix=50.0,
            positions={},  # Would normally trip
        )
        assert can_trade is True
        assert "disabled" in reason.lower()

    # check_all tests - VIX

    def test_check_all_normal_conditions(self, manager):
        """Normal equity + low VIX + no positions -> OK."""
        can_trade, reason = manager.check_all(equity=10000.0, vix=20.0, positions={})

        assert can_trade is True
        assert reason == "OK"

    def test_check_all_vix_halt(self, manager):
        """VIX above threshold -> halt with VIX value in reason."""
        can_trade, reason = manager.check_all(equity=10000.0, vix=40.0, positions={})

        assert can_trade is False
        assert "VIX halt" in reason
        assert "40.0" in reason

    def test_check_all_vix_at_threshold(self, manager):
        """VIX exactly at threshold -> halt (>= check)."""
        can_trade, reason = manager.check_all(equity=10000.0, vix=35.0, positions={})

        assert can_trade is False
        assert "VIX halt" in reason

    def test_check_all_vix_below_threshold(self, manager):
        """VIX just below threshold -> allowed."""
        can_trade, reason = manager.check_all(equity=10000.0, vix=34.9, positions={})

        assert can_trade is True

    # check_all tests - Portfolio Heat

    def test_check_all_portfolio_heat_ok(self, manager):
        """Low heat (1.5%) -> allowed."""
        positions = {
            "AAPL": {"entry_price": 150.0, "stop_loss": 147.0, "shares": 50},
        }
        can_trade, reason = manager.check_all(equity=10000.0, vix=20.0, positions=positions)

        # Heat = (150-147)*50 / 10000 * 100 = 1.5%
        assert can_trade is True

    def test_check_all_portfolio_heat_exceeded(self, manager):
        """High heat (20%) -> halt."""
        positions = {
            "AAPL": {"entry_price": 150.0, "stop_loss": 140.0, "shares": 100},
            "MSFT": {"entry_price": 350.0, "stop_loss": 330.0, "shares": 50},
        }
        can_trade, reason = manager.check_all(equity=10000.0, vix=20.0, positions=positions)

        # Heat = ((150-140)*100 + (350-330)*50) / 10000 * 100 = 20%
        assert can_trade is False
        assert "heat" in reason.lower()

    # check_all tests - Daily Loss (when enabled)

    def test_check_all_daily_loss_ok(self, config):
        """1% daily loss (below 2% threshold) -> allowed."""
        config.check_daily_loss = True
        manager = CircuitBreakerManager(config=config, initial_capital=10000.0)

        can_trade, reason = manager.check_all(equity=9900.0, vix=20.0, positions={})

        assert can_trade is True

    def test_check_all_daily_loss_exceeded(self, config):
        """2.5% daily loss (above 2% threshold) -> halt."""
        config.check_daily_loss = True
        manager = CircuitBreakerManager(config=config, initial_capital=10000.0)

        can_trade, reason = manager.check_all(equity=9750.0, vix=20.0, positions={})

        assert can_trade is False
        assert "daily_loss" in reason.lower()

    # check_all tests - Weekly Loss (when enabled)

    def test_check_all_weekly_loss_ok(self, config):
        """4% weekly loss (below 5% threshold) -> allowed."""
        config.check_weekly_loss = True
        manager = CircuitBreakerManager(config=config, initial_capital=10000.0)

        can_trade, reason = manager.check_all(equity=9600.0, vix=20.0, positions={})

        assert can_trade is True

    def test_check_all_weekly_loss_exceeded(self, config):
        """6% weekly loss (above 5% threshold) -> halt."""
        config.check_weekly_loss = True
        manager = CircuitBreakerManager(config=config, initial_capital=10000.0)

        can_trade, reason = manager.check_all(equity=9400.0, vix=20.0, positions={})

        assert can_trade is False
        assert "weekly_loss" in reason.lower()

    # check_all tests - Max Drawdown (when enabled)

    def test_check_all_drawdown_ok(self, config):
        """8.5% drawdown (below 10% threshold) -> allowed."""
        config.check_max_drawdown = True
        manager = CircuitBreakerManager(config=config, initial_capital=10000.0)

        # Update peak equity
        manager.check_all(equity=10500.0, vix=20.0, positions={})

        can_trade, reason = manager.check_all(equity=9600.0, vix=20.0, positions={})

        assert can_trade is True

    def test_check_all_drawdown_exceeded(self, config):
        """14% drawdown (above 10% threshold) -> permanent halt."""
        config.check_max_drawdown = True
        manager = CircuitBreakerManager(config=config, initial_capital=10000.0)

        # Update peak equity
        manager.check_all(equity=10500.0, vix=20.0, positions={})

        can_trade, reason = manager.check_all(equity=9000.0, vix=20.0, positions={})

        assert can_trade is False
        assert "max_drawdown" in reason.lower()
        assert "manual reset" in reason.lower()

    # check_all tests - Timed Halt

    def test_check_all_timed_halt_active(self, manager):
        """Active timed halt -> blocked with resume countdown."""
        manager.state.halted_until = datetime.now(tz=UTC) + timedelta(hours=1)
        manager.state.halt_reason = "Test halt"

        can_trade, reason = manager.check_all(equity=10000.0, vix=20.0, positions={})

        assert can_trade is False
        assert "Halted" in reason
        assert "resumes in" in reason.lower()

    def test_check_all_timed_halt_expired(self, manager):
        """Expired halt -> auto-clears and allows trading."""
        manager.state.halted_until = datetime.now(tz=UTC) - timedelta(hours=1)
        manager.state.halt_reason = "Test halt"

        can_trade, reason = manager.check_all(equity=10000.0, vix=20.0, positions={})

        assert can_trade is True
        assert manager.state.halted_until is None

    # check_all tests - Peak Equity Updates

    def test_check_all_updates_peak_equity(self, manager):
        """New high-water mark updates peak."""
        initial_peak = manager.state.peak_equity

        manager.check_all(equity=11000.0, vix=20.0, positions={})

        assert manager.state.peak_equity == 11000.0
        assert manager.state.peak_equity > initial_peak

    def test_check_all_does_not_decrease_peak(self, manager):
        """Equity below peak -> peak unchanged."""
        manager.state.peak_equity = 12000.0

        manager.check_all(equity=10000.0, vix=20.0, positions={})

        assert manager.state.peak_equity == 12000.0

    # _calculate_portfolio_heat tests

    def test_calculate_portfolio_heat_empty(self, manager):
        heat = manager._calculate_portfolio_heat(equity=10000.0, positions={})
        assert heat == 0.0

    def test_calculate_portfolio_heat_single_position(self, manager):
        positions = {
            "AAPL": {"entry_price": 100.0, "stop_loss": 95.0, "shares": 100},
        }
        heat = manager._calculate_portfolio_heat(equity=10000.0, positions=positions)

        # Risk = |100-95| * 100 = $500 = 5% of equity
        assert heat == 5.0

    def test_calculate_portfolio_heat_multiple_positions(self, manager):
        positions = {
            "AAPL": {"entry_price": 100.0, "stop_loss": 95.0, "shares": 50},  # $250
            "MSFT": {"entry_price": 350.0, "stop_loss": 340.0, "shares": 20},  # $200
        }
        heat = manager._calculate_portfolio_heat(equity=10000.0, positions=positions)

        # Total risk = $250 + $200 = $450 = 4.5%
        assert heat == 4.5

    def test_calculate_portfolio_heat_zero_equity(self, manager):
        positions = {
            "AAPL": {"entry_price": 100.0, "stop_loss": 95.0, "shares": 50},
        }
        heat = manager._calculate_portfolio_heat(equity=0.0, positions=positions)

        assert heat == 0.0

    def test_calculate_portfolio_heat_invalid_position(self, manager):
        positions = {
            "AAPL": {"entry_price": 0.0, "stop_loss": 0.0, "shares": 0},
        }
        heat = manager._calculate_portfolio_heat(equity=10000.0, positions=positions)

        assert heat == 0.0

    def test_calculate_portfolio_heat_short_position(self, manager):
        """Test heat calculation for short positions (stop > entry)."""
        positions = {
            "AAPL": {
                "entry_price": 100.0,
                "stop_loss": 105.0,
                "shares": 100,
            },  # Short
        }
        heat = manager._calculate_portfolio_heat(equity=10000.0, positions=positions)

        # Risk = |100-105| * 100 = $500 = 5%
        assert heat == 5.0

    # _trip_breaker tests

    def test_trip_breaker_sets_halt(self, config):
        """Trip sets halted_until, halt_breaker, and appends to history."""
        config.check_daily_loss = True
        manager = CircuitBreakerManager(config=config, initial_capital=10000.0)

        resume_time = datetime.now(tz=UTC) + timedelta(hours=24)
        can_trade, reason = manager._trip_breaker(
            breaker_type=BreakerType.DAILY_LOSS,
            value=3.0,
            threshold=2.0,
            resume_time=resume_time,
        )

        assert can_trade is False
        assert manager.state.halted_until == resume_time
        assert manager.state.halt_breaker == "daily_loss"
        assert len(manager.state.trip_history) == 1

    def test_trip_breaker_no_resume_time(self, config):
        """Max drawdown trip has no resume time (requires manual reset)."""
        config.check_max_drawdown = True
        manager = CircuitBreakerManager(config=config, initial_capital=10000.0)

        can_trade, reason = manager._trip_breaker(
            breaker_type=BreakerType.MAX_DRAWDOWN,
            value=12.0,
            threshold=10.0,
            resume_time=None,
        )

        assert can_trade is False
        assert "manual reset" in reason.lower()
        assert manager.state.halted_until is None

    def test_trip_breaker_calls_callback(self, config):
        """Trip invokes on_trip callback with BreakerTrip dataclass."""
        callback = Mock()
        manager = CircuitBreakerManager(config=config, initial_capital=10000.0, on_trip=callback)

        manager._trip_breaker(
            breaker_type=BreakerType.VIX_HALT,
            value=40.0,
            threshold=35.0,
            resume_time=None,
        )

        callback.assert_called_once()
        trip_arg = callback.call_args[0][0]
        assert isinstance(trip_arg, BreakerTrip)
        assert trip_arg.breaker_type == BreakerType.VIX_HALT

    def test_trip_breaker_limits_history_size(self, config):
        """Trip history capped at 100 entries to bound memory."""
        manager = CircuitBreakerManager(config=config, initial_capital=10000.0)

        for i in range(150):
            manager._trip_breaker(
                breaker_type=BreakerType.VIX_HALT,
                value=40.0,
                threshold=35.0,
                resume_time=None,
            )

        assert len(manager.state.trip_history) == 100

    # update methods tests

    def test_update_day_start(self, manager):
        manager.update_day_start(equity=11000.0)

        assert manager.state.day_start_equity == 11000.0
        assert manager.state.day_start_timestamp is not None

    def test_update_week_start(self, manager):
        manager.update_week_start(equity=11500.0)

        assert manager.state.week_start_equity == 11500.0
        assert manager.state.week_start_timestamp is not None

    # manual_reset tests

    def test_manual_reset(self, manager):
        """Reset clears halt and resets all equity baselines."""
        manager.state.halted_until = datetime.now(tz=UTC) + timedelta(hours=1)
        manager.state.halt_reason = "Test halt"
        manager.state.peak_equity = 15000.0

        manager.manual_reset(equity=10000.0)

        assert manager.state.day_start_equity == 10000.0
        assert manager.state.week_start_equity == 10000.0
        assert manager.state.peak_equity == 10000.0
        assert manager.state.halted_until is None
        assert manager.state.halt_reason == ""

    # get_status tests

    def test_get_status_normal(self, manager):
        status = manager.get_status(equity=10000.0, vix=20.0, positions={})

        assert status["enabled"] is True
        assert status["halted"] is False
        assert status["halt_reason"] == ""
        assert status["halted_until"] is None
        assert status["checks"]["vix"]["ok"] is True
        assert status["checks"]["heat"]["ok"] is True
        assert status["equity_tracking"]["current"] == 10000.0
        assert status["trip_count"] == 0

    def test_get_status_halted(self, manager):
        halt_time = datetime.now(tz=UTC) + timedelta(hours=1)
        manager.state.halted_until = halt_time
        manager.state.halt_reason = "Test halt"

        status = manager.get_status(equity=10000.0, vix=20.0, positions={})

        assert status["halted"] is True
        assert status["halt_reason"] == "Test halt"
        assert status["halted_until"] == halt_time.isoformat()

    def test_get_status_with_positions(self, manager):
        positions = {
            "AAPL": {"entry_price": 100.0, "stop_loss": 95.0, "shares": 100},
        }
        status = manager.get_status(equity=10000.0, vix=20.0, positions=positions)

        assert status["checks"]["heat"]["current"] == 5.0
        assert status["checks"]["heat"]["ok"] is True

    def test_get_status_equity_tracking(self, manager):
        manager.state.day_start_equity = 9800.0
        manager.state.week_start_equity = 9500.0
        manager.state.peak_equity = 10200.0

        status = manager.get_status(equity=10000.0, vix=20.0, positions={})

        assert status["equity_tracking"]["day_start"] == 9800.0
        assert status["equity_tracking"]["week_start"] == 9500.0
        assert status["equity_tracking"]["peak"] == 10200.0
        assert status["equity_tracking"]["current"] == 10000.0

    def test_get_status_loss_calculations(self, manager):
        manager.state.day_start_equity = 10000.0
        manager.state.week_start_equity = 10000.0
        manager.state.peak_equity = 10000.0

        status = manager.get_status(equity=9500.0, vix=20.0, positions={})

        # 5% loss across all metrics
        assert status["checks"]["daily_loss"]["current"] == 5.0
        assert status["checks"]["weekly_loss"]["current"] == 5.0
        assert status["checks"]["drawdown"]["current"] == 5.0

    # State persistence tests

    def test_save_and_load_state(self, config):
        with TemporaryDirectory() as tmpdir:
            state_file = Path(tmpdir) / "test_state.json"
            config.persist_state = True

            # Create manager and set state
            manager1 = CircuitBreakerManager(
                config=config, initial_capital=10000.0, state_file=state_file
            )
            manager1.state.day_start_equity = 9800.0
            manager1.state.peak_equity = 10500.0
            manager1.state.trip_history.append(
                {
                    "type": "vix_halt",
                    "value": 40.0,
                    "threshold": 35.0,
                    "timestamp": datetime.now(tz=UTC).isoformat(),
                    "resume_time": None,
                }
            )
            manager1._save_state()

            # Create new manager and load state
            manager2 = CircuitBreakerManager(
                config=config, initial_capital=10000.0, state_file=state_file
            )

            assert manager2.state.day_start_equity == 9800.0
            assert manager2.state.peak_equity == 10500.0
            assert len(manager2.state.trip_history) == 1

    def test_load_state_file_not_exists(self, config):
        with TemporaryDirectory() as tmpdir:
            state_file = Path(tmpdir) / "nonexistent.json"
            config.persist_state = True

            # Should not crash when file doesn't exist
            manager = CircuitBreakerManager(
                config=config, initial_capital=10000.0, state_file=state_file
            )

            assert manager.state.day_start_equity == 10000.0

    def test_max_drawdown_references_initial_capital_not_peak(self):
        """F008: Drawdown halt must compare equity to initial_capital, not peak.

        Regression: a winning streak that lifted peak to 1.5x initial should
        NOT trigger MAX_DRAWDOWN halt on a normal correction back toward
        initial. bug #57 pattern; paper_trading fixed in v3.118.0 via
        get_realized_equity — circuit_breaker.py had to be brought in line.
        """
        # Isolate max_drawdown check (disable daily/weekly which would trip first)
        cfg = MockCircuitBreakerConfig(
            check_max_drawdown=True,
            check_vix=False,
            check_heat=False,
        )
        cfg.max_drawdown_pct = 10.0
        mgr = CircuitBreakerManager(config=cfg, initial_capital=10000.0)
        # Simulate session run-up: peak advances to 15000
        mgr.check_all(equity=15000.0, vix=20.0, positions={})
        assert mgr.state.peak_equity == 15000.0
        # Correction to 9500: drop of ($15K-$9.5K)/$15K = 36.7% vs peak
        # But drop vs initial is ($10K-$9.5K)/$10K = 5%, BELOW 10% threshold
        can_trade, reason = mgr.check_all(equity=9500.0, vix=20.0, positions={})
        assert can_trade is True, (
            f"5% below initial should NOT halt (was {reason}). "
            "Old peak-based formula would have halted at 36.7%."
        )

    def test_peak_equity_sanity_cap_uses_initial_capital_not_current_peak(self, config):
        """F009: Sanity cap must reference initial_capital, not state.peak_equity.

        Regression: max_sane_peak = self.state.peak_equity * 3. If peak has
        advanced during the session (e.g. 1.5x initial), a second _load_state
        call computes cap = 1.5x * 3 = 4.5x initial, allowing a corrupted
        peak of 4x initial to slip through unchallenged. The cap must be
        anchored to initial_capital regardless of current state.
        """
        with TemporaryDirectory() as tmpdir:
            state_file = Path(tmpdir) / "peak_cap.json"
            config.persist_state = True

            manager = CircuitBreakerManager(
                config=config, initial_capital=10000.0, state_file=state_file
            )
            # Simulate a legitimate session run-up to 1.5x initial
            manager.state.peak_equity = 15000.0

            # Write a CORRUPTED state file with peak = 4x initial
            corrupted = {"peak_equity": 40000.0}
            state_file.write_text(json.dumps(corrupted), encoding="utf-8")

            # Reload should cap at 3x *initial_capital* (30000), not 3x *current peak* (45000)
            manager._load_state()
            assert manager.state.peak_equity <= 30000.0, (
                f"40000 (4x initial) should have been capped; got {manager.state.peak_equity}"
            )


# ============================================================================
# Daily Loss Circuit Breaker (detailed)
# ============================================================================


class TestDailyLossBreaker:
    """Detailed daily loss circuit breaker tests."""

    def test_trip_at_exact_threshold(self, all_checks_config):
        """Should trip when loss equals threshold exactly (>= check)."""
        mgr = CircuitBreakerManager(config=all_checks_config, initial_capital=10000.0)
        # 2.0% loss = $200, equity = $9800
        can_trade, reason = mgr.check_all(equity=9800.0, vix=20.0, positions={})
        assert can_trade is False
        assert "daily_loss" in reason.lower()

    def test_no_trip_just_below_threshold(self, all_checks_config):
        """Should not trip when loss is just below threshold."""
        mgr = CircuitBreakerManager(config=all_checks_config, initial_capital=10000.0)
        # 1.99% loss
        can_trade, _ = mgr.check_all(equity=9801.0, vix=20.0, positions={})
        assert can_trade is True

    def test_trip_well_above_threshold(self, all_checks_config):
        """Should trip when loss is well above threshold."""
        mgr = CircuitBreakerManager(config=all_checks_config, initial_capital=10000.0)
        # 5% loss
        can_trade, reason = mgr.check_all(equity=9500.0, vix=20.0, positions={})
        assert can_trade is False

    def test_resume_time_is_next_day(self, all_checks_config):
        """After daily trip, resume time should be next day at reset hour."""
        all_checks_config.daily_reset_hour_utc = 14
        mgr = CircuitBreakerManager(config=all_checks_config, initial_capital=10000.0)

        mgr.check_all(equity=9700.0, vix=20.0, positions={})  # Trip

        assert mgr.state.halted_until is not None
        # Resume should be tomorrow at 14:00 UTC
        assert mgr.state.halted_until.hour == 14

    def test_daily_trip_recorded_in_history(self, all_checks_config):
        """Trip should be recorded in trip_history."""
        mgr = CircuitBreakerManager(config=all_checks_config, initial_capital=10000.0)
        mgr.check_all(equity=9700.0, vix=20.0, positions={})

        assert len(mgr.state.trip_history) == 1
        assert mgr.state.trip_history[0]["type"] == "daily_loss"

    def test_daily_loss_with_zero_start_equity(self, all_checks_config):
        """Zero day_start_equity should be handled gracefully."""
        mgr = CircuitBreakerManager(config=all_checks_config, initial_capital=0.0)
        can_trade, _ = mgr.check_all(equity=0.0, vix=20.0, positions={})
        # Should not crash
        assert can_trade is True


# ============================================================================
# Weekly Loss Circuit Breaker (detailed)
# ============================================================================


class TestWeeklyLossBreaker:
    """Detailed weekly loss circuit breaker tests."""

    def test_trip_at_exact_threshold(self):
        cfg = MockCircuitBreakerConfig(check_weekly_loss=True, check_vix=False, check_heat=False)
        mgr = CircuitBreakerManager(config=cfg, initial_capital=10000.0)
        # 5.0% weekly loss
        can_trade, reason = mgr.check_all(equity=9500.0, vix=20.0, positions={})
        assert can_trade is False
        assert "weekly_loss" in reason.lower()

    def test_no_trip_at_4_9_percent(self):
        cfg = MockCircuitBreakerConfig(check_weekly_loss=True, check_vix=False, check_heat=False)
        mgr = CircuitBreakerManager(config=cfg, initial_capital=10000.0)
        # 4.9% weekly loss
        can_trade, _ = mgr.check_all(equity=9510.0, vix=20.0, positions={})
        assert can_trade is True

    def test_resume_time_is_next_monday(self):
        cfg = MockCircuitBreakerConfig(
            check_weekly_loss=True,
            check_vix=False,
            check_heat=False,
            weekly_reset_day=0,
        )
        mgr = CircuitBreakerManager(config=cfg, initial_capital=10000.0)
        mgr.check_all(equity=9400.0, vix=20.0, positions={})

        assert mgr.state.halted_until is not None
        # Should be a Monday
        assert mgr.state.halted_until.weekday() == 0

    def test_weekly_trip_distinct_from_daily(self):
        """Weekly and daily trips should have distinct breaker types."""
        cfg = MockCircuitBreakerConfig(
            check_weekly_loss=True,
            check_daily_loss=True,
            check_vix=False,
            check_heat=False,
        )
        mgr = CircuitBreakerManager(config=cfg, initial_capital=10000.0)
        # 6% loss trips daily first (since checked first in order)
        mgr.check_all(equity=9400.0, vix=20.0, positions={})
        assert mgr.state.halt_breaker == "daily_loss"


# ============================================================================
# Max Drawdown Circuit Breaker (detailed)
# ============================================================================


class TestMaxDrawdownBreaker:
    """Detailed max drawdown circuit breaker tests."""

    def test_permanent_halt_no_resume(self):
        cfg = MockCircuitBreakerConfig(check_max_drawdown=True, check_vix=False, check_heat=False)
        mgr = CircuitBreakerManager(config=cfg, initial_capital=10000.0)

        # Build peak to 11000, then drop to 9000 (18% drawdown)
        mgr.check_all(equity=11000.0, vix=20.0, positions={})
        can_trade, reason = mgr.check_all(equity=9000.0, vix=20.0, positions={})

        assert can_trade is False
        assert "manual reset" in reason.lower()
        assert mgr.state.halted_until is None  # No auto-resume

    def test_requires_manual_reset(self):
        # F008: isolate max_drawdown (drops trip daily_loss first at 2% if enabled).
        cfg = MockCircuitBreakerConfig(
            check_max_drawdown=True,
            check_daily_loss=False,
            check_weekly_loss=False,
            check_vix=False,
            check_heat=False,
        )
        mgr = CircuitBreakerManager(config=cfg, initial_capital=10000.0)

        # Drawdown is vs initial_capital (10000). 8500 = 15% below initial.
        mgr.check_all(equity=12000.0, vix=20.0, positions={})
        mgr.check_all(equity=8500.0, vix=20.0, positions={})

        # Still halted
        can_trade, _ = mgr.check_all(equity=8500.0, vix=20.0, positions={})
        assert can_trade is False

        # Manual reset (resume at 8500 — reset re-anchors reference)
        mgr.manual_reset(equity=8500.0)
        can_trade, _ = mgr.check_all(equity=8500.0, vix=20.0, positions={})
        assert can_trade is True

    def test_drawdown_exactly_at_threshold(self):
        cfg = MockCircuitBreakerConfig(check_max_drawdown=True, check_vix=False, check_heat=False)
        mgr = CircuitBreakerManager(config=cfg, initial_capital=10000.0)

        # Peak = 10000, 10% DD = equity 9000
        can_trade, _ = mgr.check_all(equity=9000.0, vix=20.0, positions={})
        assert can_trade is False

    def test_drawdown_just_below_threshold(self):
        cfg = MockCircuitBreakerConfig(check_max_drawdown=True, check_vix=False, check_heat=False)
        mgr = CircuitBreakerManager(config=cfg, initial_capital=10000.0)

        # 9.9% DD
        can_trade, _ = mgr.check_all(equity=9010.0, vix=20.0, positions={})
        assert can_trade is True

    def test_peak_updates_during_growth(self):
        cfg = MockCircuitBreakerConfig(check_max_drawdown=True, check_vix=False, check_heat=False)
        mgr = CircuitBreakerManager(config=cfg, initial_capital=10000.0)

        # Grow equity
        mgr.check_all(equity=11000.0, vix=20.0, positions={})
        assert mgr.state.peak_equity == 11000.0

        mgr.check_all(equity=12000.0, vix=20.0, positions={})
        assert mgr.state.peak_equity == 12000.0

        # Pull back but not enough to trip
        can_trade, _ = mgr.check_all(equity=11000.0, vix=20.0, positions={})
        assert can_trade is True  # 8.3% DD < 10%
        assert mgr.state.peak_equity == 12000.0  # Peak unchanged


# ============================================================================
# VIX Threshold (detailed)
# ============================================================================


class TestVixHalt:
    """Detailed VIX halt tests."""

    def test_vix_exactly_at_threshold(self):
        cfg = MockCircuitBreakerConfig(check_vix=True, check_heat=False)
        mgr = CircuitBreakerManager(config=cfg, initial_capital=10000.0)

        can_trade, reason = mgr.check_all(equity=10000.0, vix=35.0, positions={})
        assert can_trade is False
        assert "VIX" in reason

    def test_vix_just_below_threshold(self):
        cfg = MockCircuitBreakerConfig(check_vix=True, check_heat=False)
        mgr = CircuitBreakerManager(config=cfg, initial_capital=10000.0)

        can_trade, _ = mgr.check_all(equity=10000.0, vix=34.99, positions={})
        assert can_trade is True

    def test_vix_recovery_allows_trading(self):
        """VIX halt is temporary: trading resumes when VIX drops."""
        cfg = MockCircuitBreakerConfig(check_vix=True, check_heat=False)
        mgr = CircuitBreakerManager(config=cfg, initial_capital=10000.0)

        # VIX spikes
        can_trade, _ = mgr.check_all(equity=10000.0, vix=40.0, positions={})
        assert can_trade is False

        # VIX recovers
        can_trade, _ = mgr.check_all(equity=10000.0, vix=25.0, positions={})
        assert can_trade is True

    def test_vix_halt_does_not_set_halted_until(self):
        """VIX halt should NOT set halted_until (it is rechecked each cycle)."""
        cfg = MockCircuitBreakerConfig(check_vix=True, check_heat=False)
        mgr = CircuitBreakerManager(config=cfg, initial_capital=10000.0)

        mgr.check_all(equity=10000.0, vix=40.0, positions={})
        # VIX halt is temporary, should not persist
        assert mgr.state.halted_until is None

    def test_extreme_vix_value(self):
        """VIX = 100+ should be halted."""
        cfg = MockCircuitBreakerConfig(check_vix=True, check_heat=False)
        mgr = CircuitBreakerManager(config=cfg, initial_capital=10000.0)

        can_trade, reason = mgr.check_all(equity=10000.0, vix=100.0, positions={})
        assert can_trade is False
        assert "100.0" in reason


# ============================================================================
# Portfolio Heat (detailed)
# ============================================================================


class TestPortfolioHeat:
    """Detailed portfolio heat calculation and halt tests."""

    def test_heat_calculation_precision(self):
        """Heat should be calculated precisely."""
        cfg = MockCircuitBreakerConfig(check_heat=True, check_vix=False)
        mgr = CircuitBreakerManager(config=cfg, initial_capital=10000.0)

        # (|150-145| * 20) / 10000 * 100 = 1.0%
        positions = {
            "AAPL": {"entry_price": 150.0, "stop_loss": 145.0, "shares": 20},
        }
        heat = mgr._calculate_portfolio_heat(10000.0, positions)
        assert heat == pytest.approx(1.0)

    def test_heat_exactly_at_threshold(self):
        """Heat exactly at threshold should halt."""
        cfg = MockCircuitBreakerConfig(check_heat=True, check_vix=False, portfolio_heat_max_pct=5.0)
        mgr = CircuitBreakerManager(config=cfg, initial_capital=10000.0)

        # Heat = (|100-90| * 50) / 10000 * 100 = 5.0%
        positions = {
            "AAPL": {"entry_price": 100.0, "stop_loss": 90.0, "shares": 50},
        }
        can_trade, reason = mgr.check_all(equity=10000.0, vix=20.0, positions=positions)
        assert can_trade is False
        assert "heat" in reason.lower()

    def test_heat_just_below_threshold(self):
        """Heat just below threshold should allow trading."""
        cfg = MockCircuitBreakerConfig(check_heat=True, check_vix=False, portfolio_heat_max_pct=5.0)
        mgr = CircuitBreakerManager(config=cfg, initial_capital=10000.0)

        # Heat = (|100-90| * 49) / 10000 * 100 = 4.9%
        positions = {
            "AAPL": {"entry_price": 100.0, "stop_loss": 90.0, "shares": 49},
        }
        can_trade, _ = mgr.check_all(equity=10000.0, vix=20.0, positions=positions)
        assert can_trade is True

    def test_heat_multi_position_accumulation(self):
        """Heat from multiple positions should be summed."""
        cfg = MockCircuitBreakerConfig(check_heat=True, check_vix=False)
        mgr = CircuitBreakerManager(config=cfg, initial_capital=10000.0)

        positions = {
            "A": {"entry_price": 100.0, "stop_loss": 97.0, "shares": 50},  # 1.5%
            "B": {"entry_price": 200.0, "stop_loss": 195.0, "shares": 40},  # 2.0%
            "C": {"entry_price": 50.0, "stop_loss": 47.0, "shares": 100},  # 3.0%
        }
        heat = mgr._calculate_portfolio_heat(10000.0, positions)
        # 150 + 200 + 300 = 650 / 10000 * 100 = 6.5%
        assert heat == pytest.approx(6.5)

    def test_heat_with_short_positions(self):
        """Short positions where stop > entry should also count."""
        cfg = MockCircuitBreakerConfig(check_heat=True, check_vix=False)
        mgr = CircuitBreakerManager(config=cfg, initial_capital=10000.0)

        positions = {
            "SOXS": {
                "entry_price": 30.0,
                "stop_loss": 33.0,
                "shares": 100,
            },  # Short
        }
        heat = mgr._calculate_portfolio_heat(10000.0, positions)
        assert heat == pytest.approx(3.0)  # |30-33| * 100 / 10000 * 100

    def test_heat_recovery_when_position_closed(self):
        """Heat should decrease when a position is removed."""
        cfg = MockCircuitBreakerConfig(check_heat=True, check_vix=False, portfolio_heat_max_pct=5.0)
        mgr = CircuitBreakerManager(config=cfg, initial_capital=10000.0)

        positions = {
            "A": {"entry_price": 100.0, "stop_loss": 95.0, "shares": 60},  # 3.0%
            "B": {"entry_price": 200.0, "stop_loss": 190.0, "shares": 30},  # 3.0%
        }
        # Total 6.0% >= 5.0% => halted
        can_trade, _ = mgr.check_all(equity=10000.0, vix=20.0, positions=positions)
        assert can_trade is False

        # Close position B
        del positions["B"]
        can_trade, _ = mgr.check_all(equity=10000.0, vix=20.0, positions=positions)
        assert can_trade is True  # 3.0% < 5.0%

    def test_heat_with_missing_fields(self):
        """Positions missing fields should be treated as zero risk."""
        cfg = MockCircuitBreakerConfig(check_heat=True, check_vix=False)
        mgr = CircuitBreakerManager(config=cfg, initial_capital=10000.0)

        positions = {
            "A": {"entry_price": 100.0},  # Missing stop_loss and shares
            "B": {},  # Empty
        }
        heat = mgr._calculate_portfolio_heat(10000.0, positions)
        assert heat == 0.0

    def test_heat_with_negative_equity(self):
        """Negative equity should return 0 heat (no division by zero)."""
        cfg = MockCircuitBreakerConfig(check_heat=True, check_vix=False)
        mgr = CircuitBreakerManager(config=cfg, initial_capital=10000.0)

        positions = {
            "A": {"entry_price": 100.0, "stop_loss": 95.0, "shares": 50},
        }
        heat = mgr._calculate_portfolio_heat(-1000.0, positions)
        assert heat == 0.0


# ============================================================================
# Multiple Breakers Tripping Simultaneously
# ============================================================================


class TestMultipleBreakers:
    """Tests for scenarios where multiple breakers could trip."""

    def test_daily_checked_before_weekly(self, all_checks_manager):
        """Daily loss check comes before weekly, so daily should trip first."""
        # 6% loss trips both daily (>2%) and weekly (>5%)
        can_trade, reason = all_checks_manager.check_all(equity=9400.0, vix=20.0, positions={})
        assert can_trade is False
        assert "daily_loss" in reason.lower()

    def test_vix_checked_after_loss_breakers(self):
        """If loss breakers are disabled, VIX check is still evaluated."""
        cfg = MockCircuitBreakerConfig(check_vix=True, check_heat=False)
        mgr = CircuitBreakerManager(config=cfg, initial_capital=10000.0)

        can_trade, reason = mgr.check_all(equity=5000.0, vix=40.0, positions={})
        assert can_trade is False
        assert "VIX" in reason

    def test_heat_checked_after_vix(self):
        """If VIX is OK but heat is too high, heat should trigger."""
        cfg = MockCircuitBreakerConfig(check_vix=True, check_heat=True, portfolio_heat_max_pct=3.0)
        mgr = CircuitBreakerManager(config=cfg, initial_capital=10000.0)

        positions = {
            "A": {"entry_price": 100.0, "stop_loss": 90.0, "shares": 50},  # 5% heat
        }
        can_trade, reason = mgr.check_all(equity=10000.0, vix=20.0, positions=positions)
        assert can_trade is False
        assert "heat" in reason.lower()

    def test_timed_halt_takes_priority(self, all_checks_manager):
        """Active timed halt takes priority over all checks."""
        all_checks_manager.state.halted_until = datetime.now(tz=UTC) + timedelta(hours=1)
        all_checks_manager.state.halt_reason = "Previous daily trip"

        can_trade, reason = all_checks_manager.check_all(
            equity=10000.0,
            vix=20.0,
            positions={},  # Everything normal
        )
        assert can_trade is False
        assert "resumes in" in reason.lower()


# ============================================================================
# State Persistence (expanded)
# ============================================================================


class TestStatePersistence:
    """Tests for save/load of circuit breaker state."""

    def test_save_creates_file(self, tmp_path):
        state_file = tmp_path / "cb_state.json"
        cfg = MockCircuitBreakerConfig(persist_state=True)
        mgr = CircuitBreakerManager(config=cfg, initial_capital=10000.0, state_file=state_file)
        mgr._save_state()
        assert _store_path(tmp_path, state_file).exists()

    def test_save_load_roundtrip(self, tmp_path):
        """State should survive save/load cycle."""
        state_file = tmp_path / "cb_state.json"
        cfg = MockCircuitBreakerConfig(persist_state=True)

        # Create and modify state
        mgr1 = CircuitBreakerManager(config=cfg, initial_capital=10000.0, state_file=state_file)
        mgr1.state.day_start_equity = 9800.0
        mgr1.state.week_start_equity = 9500.0
        mgr1.state.peak_equity = 10500.0
        mgr1.state.halt_reason = "test halt"
        mgr1.state.halted_until = datetime(2026, 2, 1, 14, 0, 0, tzinfo=UTC)
        mgr1._save_state()

        # Load into new manager
        mgr2 = CircuitBreakerManager(config=cfg, initial_capital=10000.0, state_file=state_file)
        assert mgr2.state.day_start_equity == 9800.0
        assert mgr2.state.week_start_equity == 9500.0
        assert mgr2.state.peak_equity == 10500.0
        assert mgr2.state.halt_reason == "test halt"
        assert mgr2.state.halted_until is not None

    def test_load_with_trip_history(self, tmp_path):
        """Trip history should persist."""
        state_file = tmp_path / "cb_state.json"
        cfg = MockCircuitBreakerConfig(persist_state=True)

        mgr1 = CircuitBreakerManager(config=cfg, initial_capital=10000.0, state_file=state_file)
        mgr1.state.trip_history = [
            {
                "type": "vix_halt",
                "value": 40.0,
                "threshold": 35.0,
                "timestamp": "2026-01-15T10:00:00",
                "resume_time": None,
            },
            {
                "type": "daily_loss",
                "value": 3.0,
                "threshold": 2.0,
                "timestamp": "2026-01-15T14:00:00",
                "resume_time": "2026-01-16T14:00:00",
            },
        ]
        mgr1._save_state()

        mgr2 = CircuitBreakerManager(config=cfg, initial_capital=10000.0, state_file=state_file)
        assert len(mgr2.state.trip_history) == 2
        assert mgr2.state.trip_history[0]["type"] == "vix_halt"

    def test_persist_on_check(self, tmp_path):
        """check_all should auto-save when persist_state=True."""
        state_file = tmp_path / "cb_state.json"
        cfg = MockCircuitBreakerConfig(persist_state=True)
        mgr = CircuitBreakerManager(config=cfg, initial_capital=10000.0, state_file=state_file)

        mgr.check_all(equity=10500.0, vix=20.0, positions={})

        # File should exist and contain updated peak
        store_file = _store_path(tmp_path, state_file)
        assert store_file.exists()
        data = json.loads(store_file.read_text(encoding="utf-8"))
        assert data["peak_equity"] == 10500.0

    def test_persist_on_trip(self, tmp_path):
        """Tripping a breaker should auto-save when persist_state=True."""
        state_file = tmp_path / "cb_state.json"
        cfg = MockCircuitBreakerConfig(
            persist_state=True,
            check_daily_loss=True,
            check_vix=False,
            check_heat=False,
        )
        mgr = CircuitBreakerManager(config=cfg, initial_capital=10000.0, state_file=state_file)
        mgr.check_all(equity=9700.0, vix=20.0, positions={})

        data = json.loads(_store_path(tmp_path, state_file).read_text(encoding="utf-8"))
        assert data["halt_breaker"] == "daily_loss"
        assert len(data["trip_history"]) == 1


# ============================================================================
# Daily/Weekly Reset Logic
# ============================================================================


class TestResetLogic:
    """Tests for _check_reset daily and weekly equity reset."""

    def test_daily_reset_on_new_day(self):
        """Day start equity should update when crossing reset hour."""
        cfg = MockCircuitBreakerConfig(daily_reset_hour_utc=14)
        mgr = CircuitBreakerManager(config=cfg, initial_capital=10000.0)

        # Set day_start to yesterday
        yesterday = datetime.now(tz=UTC) - timedelta(days=1)
        mgr.state.day_start_timestamp = yesterday
        mgr.state.day_start_equity = 9500.0

        # Simulate check at reset hour on new day
        now = datetime.now(tz=UTC).replace(hour=14, minute=0, second=0)
        if now.date() <= yesterday.date():
            now += timedelta(days=1)
        mgr._check_reset(now, equity=10200.0)

        assert mgr.state.day_start_equity == 10200.0

    def test_no_daily_reset_same_day(self):
        """Day start should NOT reset if still same day."""
        cfg = MockCircuitBreakerConfig(daily_reset_hour_utc=14)
        mgr = CircuitBreakerManager(config=cfg, initial_capital=10000.0)

        now = datetime.now(tz=UTC).replace(hour=14, minute=0)
        mgr.state.day_start_timestamp = now - timedelta(hours=1)  # Same day
        mgr.state.day_start_equity = 9500.0

        mgr._check_reset(now, equity=10200.0)
        # Should not change since same day
        assert mgr.state.day_start_equity == 9500.0

    def test_weekly_reset_on_correct_day(self):
        """Week start equity should update on weekly reset day."""
        cfg = MockCircuitBreakerConfig(weekly_reset_day=0)  # Monday
        mgr = CircuitBreakerManager(config=cfg, initial_capital=10000.0)

        # Set week start to 8 days ago
        eight_days_ago = datetime.now(tz=UTC) - timedelta(days=8)
        mgr.state.week_start_timestamp = eight_days_ago
        mgr.state.week_start_equity = 9000.0

        # Find next Monday
        now = datetime.now(tz=UTC)
        days_until_monday = (0 - now.weekday()) % 7
        if days_until_monday == 0:
            next_monday = now
        else:
            next_monday = now + timedelta(days=days_until_monday)

        # Ensure it is at least 7 days after week_start
        if (next_monday.date() - eight_days_ago.date()).days < 7:
            next_monday += timedelta(days=7)

        mgr._check_reset(next_monday, equity=10500.0)
        assert mgr.state.week_start_equity == 10500.0


# ============================================================================
# get_status comprehensive
# ============================================================================


class TestGetStatusComprehensive:
    """Comprehensive tests for get_status()."""

    def test_all_fields_present(self, manager):
        status = manager.get_status(equity=10000.0, vix=20.0, positions={})

        assert "enabled" in status
        assert "halted" in status
        assert "halt_reason" in status
        assert "halted_until" in status
        assert "checks" in status
        assert "equity_tracking" in status
        assert "trip_count" in status

    def test_checks_structure(self, manager):
        status = manager.get_status(equity=10000.0, vix=20.0, positions={})
        checks = status["checks"]

        for key in ["daily_loss", "weekly_loss", "drawdown", "vix", "heat"]:
            assert key in checks
            assert "current" in checks[key]
            assert "limit" in checks[key]
            assert "ok" in checks[key]

    def test_equity_tracking_structure(self, manager):
        status = manager.get_status(equity=10000.0, vix=20.0, positions={})
        et = status["equity_tracking"]

        assert "day_start" in et
        assert "week_start" in et
        assert "peak" in et
        assert "current" in et
        assert et["current"] == 10000.0

    def test_loss_percentages_correct(self, manager):
        """Loss percentages should be computed correctly."""
        manager.state.day_start_equity = 10000.0
        manager.state.week_start_equity = 10000.0
        manager.state.peak_equity = 10000.0

        status = manager.get_status(equity=9700.0, vix=20.0, positions={})
        assert status["checks"]["daily_loss"]["current"] == pytest.approx(3.0)
        assert status["checks"]["weekly_loss"]["current"] == pytest.approx(3.0)
        assert status["checks"]["drawdown"]["current"] == pytest.approx(3.0)

    def test_vix_status(self, manager):
        status = manager.get_status(equity=10000.0, vix=36.0, positions={})
        assert status["checks"]["vix"]["current"] == 36.0
        assert status["checks"]["vix"]["ok"] is False

    def test_heat_status_with_positions(self, manager):
        positions = {
            "A": {"entry_price": 100.0, "stop_loss": 95.0, "shares": 100},
        }
        status = manager.get_status(equity=10000.0, vix=20.0, positions=positions)
        assert status["checks"]["heat"]["current"] == pytest.approx(5.0)

    def test_trip_count_reflects_history(self, manager):
        manager.state.trip_history = [
            {
                "type": "t",
                "value": 0,
                "threshold": 0,
                "timestamp": "",
                "resume_time": None,
            },
            {
                "type": "t",
                "value": 0,
                "threshold": 0,
                "timestamp": "",
                "resume_time": None,
            },
        ]
        status = manager.get_status(equity=10000.0, vix=20.0, positions={})
        assert status["trip_count"] == 2


# ============================================================================
# Next Reset Time Calculations
# ============================================================================


class TestNextResetTimes:
    """Tests for _get_next_daily_reset and _get_next_weekly_reset."""

    def test_next_daily_reset_is_tomorrow(self, manager):
        now = datetime(2026, 1, 15, 10, 0, 0, tzinfo=UTC)
        reset = manager._get_next_daily_reset(now)
        assert reset.date() == (now + timedelta(days=1)).date()
        assert reset.hour == 14  # default reset hour

    def test_next_weekly_reset_is_next_monday(self, manager):
        # Wednesday
        now = datetime(2026, 1, 14, 10, 0, 0, tzinfo=UTC)  # Wednesday
        reset = manager._get_next_weekly_reset(now)
        assert reset.weekday() == 0  # Monday

    def test_next_weekly_reset_on_monday_goes_to_next(self, manager):
        """If today is Monday, next weekly reset should be 7 days later."""
        now = datetime(2026, 1, 19, 10, 0, 0, tzinfo=UTC)  # Monday
        reset = manager._get_next_weekly_reset(now)
        assert reset.weekday() == 0
        assert (reset.date() - now.date()).days == 7


# ============================================================================
# Equity Update Persistence
# ============================================================================


class TestEquityUpdates:
    """Tests for update_day_start and update_week_start with persistence."""

    def test_update_day_start_sets_equity_and_timestamp(self, manager):
        manager.update_day_start(equity=10500.0)
        assert manager.state.day_start_equity == 10500.0
        assert manager.state.day_start_timestamp is not None

    def test_update_week_start_sets_equity_and_timestamp(self, manager):
        manager.update_week_start(equity=10800.0)
        assert manager.state.week_start_equity == 10800.0
        assert manager.state.week_start_timestamp is not None

    def test_update_day_persists_state(self, tmp_path):
        state_file = tmp_path / "cb_state.json"
        cfg = MockCircuitBreakerConfig(persist_state=True)
        mgr = CircuitBreakerManager(config=cfg, initial_capital=10000.0, state_file=state_file)
        mgr.update_day_start(equity=10200.0)

        data = json.loads(_store_path(tmp_path, state_file).read_text(encoding="utf-8"))
        assert data["day_start_equity"] == 10200.0


# ============================================================================
# Manual Reset (expanded)
# ============================================================================


class TestManualResetExpanded:
    """Expanded tests for manual_reset()."""

    def test_clears_all_halt_state(self, manager):
        manager.state.halted_until = datetime.now(tz=UTC) + timedelta(hours=5)
        manager.state.halt_reason = "MAX_DRAWDOWN"
        manager.state.halt_breaker = "max_drawdown"
        manager.state.peak_equity = 15000.0

        manager.manual_reset(equity=9000.0)

        assert manager.state.halted_until is None
        assert manager.state.halt_reason == ""
        assert manager.state.halt_breaker is None
        assert manager.state.peak_equity == 9000.0
        assert manager.state.day_start_equity == 9000.0
        assert manager.state.week_start_equity == 9000.0

    def test_manual_reset_allows_trading_again(self):
        """After manual reset, trading should resume."""
        # F008: isolate max_drawdown (other breakers would trip at smaller drops).
        cfg = MockCircuitBreakerConfig(
            check_max_drawdown=True,
            check_daily_loss=False,
            check_weekly_loss=False,
            check_vix=False,
            check_heat=False,
        )
        mgr = CircuitBreakerManager(config=cfg, initial_capital=10000.0)

        # Trip max drawdown: 8500 = 15% below initial (>10% threshold)
        mgr.check_all(equity=12000.0, vix=20.0, positions={})
        mgr.check_all(equity=8500.0, vix=20.0, positions={})

        can_trade, _ = mgr.check_all(equity=8500.0, vix=20.0, positions={})
        assert can_trade is False

        mgr.manual_reset(equity=8500.0)

        can_trade, _ = mgr.check_all(equity=8500.0, vix=20.0, positions={})
        assert can_trade is True


# ============================================================================
# Edge Case Tests
# ============================================================================


class TestCircuitBreakerEdgeCases:
    """Edge case tests for CircuitBreakerManager."""

    def test_zero_initial_capital(self):
        """Zero capital -> no crash, graceful pass."""
        config = MockCircuitBreakerConfig()
        manager = CircuitBreakerManager(config=config, initial_capital=0.0)

        can_trade, reason = manager.check_all(equity=0.0, vix=20.0, positions={})
        assert can_trade is True

    def test_negative_equity(self):
        """Negative equity (margin call) -> daily loss trips."""
        config = MockCircuitBreakerConfig()
        config.check_daily_loss = True
        manager = CircuitBreakerManager(config=config, initial_capital=10000.0)

        can_trade, reason = manager.check_all(equity=-1000.0, vix=20.0, positions={})

        assert can_trade is False

    def test_very_high_vix(self):
        """VIX=100 -> halt with value in reason string."""
        config = MockCircuitBreakerConfig()
        manager = CircuitBreakerManager(config=config, initial_capital=10000.0)

        can_trade, reason = manager.check_all(equity=10000.0, vix=100.0, positions={})

        assert can_trade is False
        assert "100.0" in reason

    def test_zero_vix(self):
        """VIX=0 -> no halt."""
        config = MockCircuitBreakerConfig()
        manager = CircuitBreakerManager(config=config, initial_capital=10000.0)

        can_trade, reason = manager.check_all(equity=10000.0, vix=0.0, positions={})

        assert can_trade is True

    def test_missing_position_fields(self):
        """Position with missing stop_loss/shares -> 0 heat."""
        config = MockCircuitBreakerConfig()
        manager = CircuitBreakerManager(config=config, initial_capital=10000.0)

        positions = {
            "AAPL": {"entry_price": 100.0},
        }

        heat = manager._calculate_portfolio_heat(equity=10000.0, positions=positions)
        assert heat == 0.0

    def test_custom_time_override(self):
        """Passing current_time past halt expiry -> allowed."""
        config = MockCircuitBreakerConfig()
        manager = CircuitBreakerManager(config=config, initial_capital=10000.0)

        future = datetime.now(tz=UTC) + timedelta(hours=1)
        manager.state.halted_until = future
        manager.state.halt_reason = "Test"

        past_halt = future + timedelta(hours=1)
        can_trade, reason = manager.check_all(
            equity=10000.0, vix=20.0, positions={}, current_time=past_halt
        )

        assert can_trade is True

    def test_callback_exception_handling(self):
        """Callback exception -> swallowed, no crash."""
        config = MockCircuitBreakerConfig()

        def bad_callback(trip):
            raise Exception("Callback error")

        manager = CircuitBreakerManager(
            config=config, initial_capital=10000.0, on_trip=bad_callback
        )

        manager._trip_breaker(
            breaker_type=BreakerType.VIX_HALT,
            value=40.0,
            threshold=35.0,
            resume_time=None,
        )

    def test_all_checks_disabled(self):
        """All checks disabled -> always allows trading regardless of inputs."""
        config = MockCircuitBreakerConfig()
        config.check_vix = False
        config.check_heat = False

        manager = CircuitBreakerManager(config=config, initial_capital=10000.0)

        can_trade, reason = manager.check_all(
            equity=1000.0,
            vix=100.0,
            positions={
                "AAPL": {
                    "entry_price": 100.0,
                    "stop_loss": 50.0,
                    "shares": 1000,
                }
            },
        )

        assert can_trade is True


# ============================================================================
# Integration Tests
# ============================================================================


class TestCircuitBreakerIntegration:
    """Integration tests for CircuitBreakerManager."""

    def test_full_trading_day_scenario(self):
        """Test a complete trading day with various circuit breaker scenarios."""
        config = MockCircuitBreakerConfig()
        config.check_daily_loss = True
        # Disable VIX and heat checks to isolate daily loss testing
        config.check_vix = False
        config.check_heat = False
        manager = CircuitBreakerManager(config=config, initial_capital=10000.0)

        # Morning: Start trading
        manager.update_day_start(equity=10000.0)

        # Trade 1: Small loss (1%)
        can_trade, _ = manager.check_all(equity=9900.0, vix=18.0, positions={})
        assert can_trade is True

        # Trade 2: Small loss (1.5% total - still under 2% threshold)
        can_trade, _ = manager.check_all(equity=9850.0, vix=19.0, positions={})
        assert can_trade is True

        # Trade 3: Hit exactly 2% loss, trips daily limit (>= threshold)
        can_trade, reason = manager.check_all(equity=9800.0, vix=20.0, positions={})
        assert can_trade is False
        assert "daily_loss" in reason.lower()

        # Verify halt is set
        assert manager.state.halted_until is not None

    def test_vix_spike_recovery_scenario(self):
        """Test VIX spike and recovery."""
        config = MockCircuitBreakerConfig()
        manager = CircuitBreakerManager(config=config, initial_capital=10000.0)

        # Normal conditions
        can_trade, _ = manager.check_all(equity=10000.0, vix=20.0, positions={})
        assert can_trade is True

        # VIX spikes
        can_trade, _ = manager.check_all(equity=10000.0, vix=40.0, positions={})
        assert can_trade is False

        # VIX recovers
        can_trade, _ = manager.check_all(equity=10000.0, vix=25.0, positions={})
        assert can_trade is True

    def test_portfolio_heat_management(self):
        """Test portfolio heat accumulation and management."""
        config = MockCircuitBreakerConfig()
        manager = CircuitBreakerManager(config=config, initial_capital=10000.0)

        # Start with one position - calculate heat: (100-97)*100 / 10000 * 100 = 3%
        positions = {
            "AAPL": {
                "entry_price": 100.0,
                "stop_loss": 97.0,
                "shares": 100,
            },  # 3% heat
        }
        can_trade, _ = manager.check_all(equity=10000.0, vix=20.0, positions=positions)
        assert can_trade is True

        # Add more positions - heat: (350-340)*20 / 10000 * 100 = 2%
        # Total: 3% + 2% = 5% < 6%
        positions["MSFT"] = {
            "entry_price": 350.0,
            "stop_loss": 340.0,
            "shares": 20,  # 2% heat to stay under
        }
        can_trade, _ = manager.check_all(equity=10000.0, vix=20.0, positions=positions)
        assert can_trade is True  # 3% + 2% = 5% < 6%

        # Add another position that tips over the limit
        positions["GOOGL"] = {
            "entry_price": 140.0,
            "stop_loss": 130.0,
            "shares": 20,
        }  # +2% heat
        # Total heat now = 3% + 2% + 2% = 7% > 6%
        can_trade, _ = manager.check_all(equity=10000.0, vix=20.0, positions=positions)
        assert can_trade is False

        # Close a position, heat decreases
        del positions["GOOGL"]
        can_trade, _ = manager.check_all(equity=10000.0, vix=20.0, positions=positions)
        assert can_trade is True

    def test_recovery_from_max_drawdown(self):
        """Test manual reset after max drawdown halt."""
        # F008: isolate max_drawdown; other breakers would trip first at 2%.
        config = MockCircuitBreakerConfig(
            check_max_drawdown=True,
            check_daily_loss=False,
            check_weekly_loss=False,
        )
        manager = CircuitBreakerManager(config=config, initial_capital=10000.0)

        # 8500 = 15% DD vs initial_capital (above 10% threshold).
        manager.check_all(equity=11000.0, vix=20.0, positions={})
        manager.check_all(equity=8500.0, vix=20.0, positions={})

        can_trade, reason = manager.check_all(equity=8500.0, vix=20.0, positions={})
        assert can_trade is False
        assert "manual reset" in reason.lower()

        # Manual reset
        manager.manual_reset(equity=9000.0)

        can_trade, _ = manager.check_all(equity=9000.0, vix=20.0, positions={})
        assert can_trade is True
        assert manager.state.peak_equity == 9000.0
