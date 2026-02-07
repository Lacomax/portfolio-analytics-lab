#!/usr/bin/env python3
"""
Expanded Circuit Breaker Tests
===============================
Extends coverage of src/risk/circuit_breaker.py from 25% to comprehensive.

Tests cover:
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
from datetime import datetime, timedelta
from pathlib import Path
from tempfile import TemporaryDirectory

import pytest

from src.risk.circuit_breaker import (
    CircuitBreakerManager,
)

# =============================================================================
# Mock Configuration
# =============================================================================


@dataclass
class MockCBConfig:
    """Mock circuit breaker configuration with all toggles."""

    enabled: bool = True
    daily_loss_pct: float = 2.0
    weekly_loss_pct: float = 5.0
    max_drawdown_pct: float = 10.0
    vix_halt_level: float = 35.0
    portfolio_heat_max_pct: float = 6.0
    daily_reset_hour_utc: int = 14
    weekly_reset_day: int = 0  # Monday
    persist_state: bool = False
    check_daily_loss: bool = False
    check_weekly_loss: bool = False
    check_max_drawdown: bool = False
    check_vix: bool = True
    check_heat: bool = True


# =============================================================================
# Fixtures
# =============================================================================


@pytest.fixture
def config():
    return MockCBConfig()


@pytest.fixture
def all_checks_config():
    """Config with ALL checks enabled."""
    return MockCBConfig(
        check_daily_loss=True,
        check_weekly_loss=True,
        check_max_drawdown=True,
        check_vix=True,
        check_heat=True,
    )


@pytest.fixture
def manager(config):
    return CircuitBreakerManager(config=config, initial_capital=10000.0)


@pytest.fixture
def all_checks_manager(all_checks_config):
    return CircuitBreakerManager(config=all_checks_config, initial_capital=10000.0)


# =============================================================================
# Daily Loss Circuit Breaker (detailed)
# =============================================================================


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


# =============================================================================
# Weekly Loss Circuit Breaker (detailed)
# =============================================================================


class TestWeeklyLossBreaker:
    """Detailed weekly loss circuit breaker tests."""

    def test_trip_at_exact_threshold(self):
        cfg = MockCBConfig(check_weekly_loss=True, check_vix=False, check_heat=False)
        mgr = CircuitBreakerManager(config=cfg, initial_capital=10000.0)
        # 5.0% weekly loss
        can_trade, reason = mgr.check_all(equity=9500.0, vix=20.0, positions={})
        assert can_trade is False
        assert "weekly_loss" in reason.lower()

    def test_no_trip_at_4_9_percent(self):
        cfg = MockCBConfig(check_weekly_loss=True, check_vix=False, check_heat=False)
        mgr = CircuitBreakerManager(config=cfg, initial_capital=10000.0)
        # 4.9% weekly loss
        can_trade, _ = mgr.check_all(equity=9510.0, vix=20.0, positions={})
        assert can_trade is True

    def test_resume_time_is_next_monday(self):
        cfg = MockCBConfig(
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
        cfg = MockCBConfig(
            check_weekly_loss=True,
            check_daily_loss=True,
            check_vix=False,
            check_heat=False,
        )
        mgr = CircuitBreakerManager(config=cfg, initial_capital=10000.0)
        # 6% loss trips daily first (since checked first in order)
        mgr.check_all(equity=9400.0, vix=20.0, positions={})
        assert mgr.state.halt_breaker == "daily_loss"


# =============================================================================
# Max Drawdown Circuit Breaker (detailed)
# =============================================================================


class TestMaxDrawdownBreaker:
    """Detailed max drawdown circuit breaker tests."""

    def test_permanent_halt_no_resume(self):
        cfg = MockCBConfig(check_max_drawdown=True, check_vix=False, check_heat=False)
        mgr = CircuitBreakerManager(config=cfg, initial_capital=10000.0)

        # Build peak to 11000, then drop to 9000 (18% drawdown)
        mgr.check_all(equity=11000.0, vix=20.0, positions={})
        can_trade, reason = mgr.check_all(equity=9000.0, vix=20.0, positions={})

        assert can_trade is False
        assert "manual reset" in reason.lower()
        assert mgr.state.halted_until is None  # No auto-resume

    def test_requires_manual_reset(self):
        cfg = MockCBConfig(check_max_drawdown=True, check_vix=False, check_heat=False)
        mgr = CircuitBreakerManager(config=cfg, initial_capital=10000.0)

        mgr.check_all(equity=12000.0, vix=20.0, positions={})
        mgr.check_all(equity=10000.0, vix=20.0, positions={})  # 16.7% DD

        # Still halted
        can_trade, _ = mgr.check_all(equity=10000.0, vix=20.0, positions={})
        assert can_trade is False

        # Manual reset
        mgr.manual_reset(equity=10000.0)
        can_trade, _ = mgr.check_all(equity=10000.0, vix=20.0, positions={})
        assert can_trade is True

    def test_drawdown_exactly_at_threshold(self):
        cfg = MockCBConfig(check_max_drawdown=True, check_vix=False, check_heat=False)
        mgr = CircuitBreakerManager(config=cfg, initial_capital=10000.0)

        # Peak = 10000, 10% DD = equity 9000
        can_trade, _ = mgr.check_all(equity=9000.0, vix=20.0, positions={})
        assert can_trade is False

    def test_drawdown_just_below_threshold(self):
        cfg = MockCBConfig(check_max_drawdown=True, check_vix=False, check_heat=False)
        mgr = CircuitBreakerManager(config=cfg, initial_capital=10000.0)

        # 9.9% DD
        can_trade, _ = mgr.check_all(equity=9010.0, vix=20.0, positions={})
        assert can_trade is True

    def test_peak_updates_during_growth(self):
        cfg = MockCBConfig(check_max_drawdown=True, check_vix=False, check_heat=False)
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


# =============================================================================
# VIX Threshold (detailed)
# =============================================================================


class TestVixHalt:
    """Detailed VIX halt tests."""

    def test_vix_exactly_at_threshold(self):
        cfg = MockCBConfig(check_vix=True, check_heat=False)
        mgr = CircuitBreakerManager(config=cfg, initial_capital=10000.0)

        can_trade, reason = mgr.check_all(equity=10000.0, vix=35.0, positions={})
        assert can_trade is False
        assert "VIX" in reason

    def test_vix_just_below_threshold(self):
        cfg = MockCBConfig(check_vix=True, check_heat=False)
        mgr = CircuitBreakerManager(config=cfg, initial_capital=10000.0)

        can_trade, _ = mgr.check_all(equity=10000.0, vix=34.99, positions={})
        assert can_trade is True

    def test_vix_recovery_allows_trading(self):
        """VIX halt is temporary: trading resumes when VIX drops."""
        cfg = MockCBConfig(check_vix=True, check_heat=False)
        mgr = CircuitBreakerManager(config=cfg, initial_capital=10000.0)

        # VIX spikes
        can_trade, _ = mgr.check_all(equity=10000.0, vix=40.0, positions={})
        assert can_trade is False

        # VIX recovers
        can_trade, _ = mgr.check_all(equity=10000.0, vix=25.0, positions={})
        assert can_trade is True

    def test_vix_halt_does_not_set_halted_until(self):
        """VIX halt should NOT set halted_until (it is rechecked each cycle)."""
        cfg = MockCBConfig(check_vix=True, check_heat=False)
        mgr = CircuitBreakerManager(config=cfg, initial_capital=10000.0)

        mgr.check_all(equity=10000.0, vix=40.0, positions={})
        # VIX halt is temporary, should not persist
        assert mgr.state.halted_until is None

    def test_extreme_vix_value(self):
        """VIX = 100+ should be halted."""
        cfg = MockCBConfig(check_vix=True, check_heat=False)
        mgr = CircuitBreakerManager(config=cfg, initial_capital=10000.0)

        can_trade, reason = mgr.check_all(equity=10000.0, vix=100.0, positions={})
        assert can_trade is False
        assert "100.0" in reason


# =============================================================================
# Portfolio Heat (detailed)
# =============================================================================


class TestPortfolioHeat:
    """Detailed portfolio heat calculation and halt tests."""

    def test_heat_calculation_precision(self):
        """Heat should be calculated precisely."""
        cfg = MockCBConfig(check_heat=True, check_vix=False)
        mgr = CircuitBreakerManager(config=cfg, initial_capital=10000.0)

        # (|150-145| * 20) / 10000 * 100 = 1.0%
        positions = {
            "AAPL": {"entry_price": 150.0, "stop_loss": 145.0, "shares": 20},
        }
        heat = mgr._calculate_portfolio_heat(10000.0, positions)
        assert heat == pytest.approx(1.0)

    def test_heat_exactly_at_threshold(self):
        """Heat exactly at threshold should halt."""
        cfg = MockCBConfig(check_heat=True, check_vix=False, portfolio_heat_max_pct=5.0)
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
        cfg = MockCBConfig(check_heat=True, check_vix=False, portfolio_heat_max_pct=5.0)
        mgr = CircuitBreakerManager(config=cfg, initial_capital=10000.0)

        # Heat = (|100-90| * 49) / 10000 * 100 = 4.9%
        positions = {
            "AAPL": {"entry_price": 100.0, "stop_loss": 90.0, "shares": 49},
        }
        can_trade, _ = mgr.check_all(equity=10000.0, vix=20.0, positions=positions)
        assert can_trade is True

    def test_heat_multi_position_accumulation(self):
        """Heat from multiple positions should be summed."""
        cfg = MockCBConfig(check_heat=True, check_vix=False)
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
        cfg = MockCBConfig(check_heat=True, check_vix=False)
        mgr = CircuitBreakerManager(config=cfg, initial_capital=10000.0)

        positions = {
            "SOXS": {"entry_price": 30.0, "stop_loss": 33.0, "shares": 100},  # Short
        }
        heat = mgr._calculate_portfolio_heat(10000.0, positions)
        assert heat == pytest.approx(3.0)  # |30-33| * 100 / 10000 * 100

    def test_heat_recovery_when_position_closed(self):
        """Heat should decrease when a position is removed."""
        cfg = MockCBConfig(check_heat=True, check_vix=False, portfolio_heat_max_pct=5.0)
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
        cfg = MockCBConfig(check_heat=True, check_vix=False)
        mgr = CircuitBreakerManager(config=cfg, initial_capital=10000.0)

        positions = {
            "A": {"entry_price": 100.0},  # Missing stop_loss and shares
            "B": {},  # Empty
        }
        heat = mgr._calculate_portfolio_heat(10000.0, positions)
        assert heat == 0.0

    def test_heat_with_negative_equity(self):
        """Negative equity should return 0 heat (no division by zero)."""
        cfg = MockCBConfig(check_heat=True, check_vix=False)
        mgr = CircuitBreakerManager(config=cfg, initial_capital=10000.0)

        positions = {
            "A": {"entry_price": 100.0, "stop_loss": 95.0, "shares": 50},
        }
        heat = mgr._calculate_portfolio_heat(-1000.0, positions)
        assert heat == 0.0


# =============================================================================
# Multiple Breakers Tripping Simultaneously
# =============================================================================


class TestMultipleBreakers:
    """Tests for scenarios where multiple breakers could trip."""

    def test_daily_checked_before_weekly(self, all_checks_manager):
        """Daily loss check comes before weekly, so daily should trip first."""
        # 6% loss trips both daily (>2%) and weekly (>5%)
        can_trade, reason = all_checks_manager.check_all(
            equity=9400.0, vix=20.0, positions={}
        )
        assert can_trade is False
        assert "daily_loss" in reason.lower()

    def test_vix_checked_after_loss_breakers(self):
        """If loss breakers are disabled, VIX check is still evaluated."""
        cfg = MockCBConfig(check_vix=True, check_heat=False)
        mgr = CircuitBreakerManager(config=cfg, initial_capital=10000.0)

        can_trade, reason = mgr.check_all(equity=5000.0, vix=40.0, positions={})
        assert can_trade is False
        assert "VIX" in reason

    def test_heat_checked_after_vix(self):
        """If VIX is OK but heat is too high, heat should trigger."""
        cfg = MockCBConfig(check_vix=True, check_heat=True, portfolio_heat_max_pct=3.0)
        mgr = CircuitBreakerManager(config=cfg, initial_capital=10000.0)

        positions = {
            "A": {"entry_price": 100.0, "stop_loss": 90.0, "shares": 50},  # 5% heat
        }
        can_trade, reason = mgr.check_all(equity=10000.0, vix=20.0, positions=positions)
        assert can_trade is False
        assert "heat" in reason.lower()

    def test_timed_halt_takes_priority(self, all_checks_manager):
        """Active timed halt takes priority over all checks."""
        all_checks_manager.state.halted_until = datetime.now() + timedelta(hours=1)
        all_checks_manager.state.halt_reason = "Previous daily trip"

        can_trade, reason = all_checks_manager.check_all(
            equity=10000.0,
            vix=20.0,
            positions={},  # Everything normal
        )
        assert can_trade is False
        assert "resumes in" in reason.lower()


# =============================================================================
# State Persistence
# =============================================================================


class TestStatePersistence:
    """Tests for save/load of circuit breaker state."""

    def test_save_creates_file(self):
        with TemporaryDirectory() as tmpdir:
            state_file = Path(tmpdir) / "cb_state.json"
            cfg = MockCBConfig(persist_state=True)
            mgr = CircuitBreakerManager(
                config=cfg, initial_capital=10000.0, state_file=state_file
            )
            mgr._save_state()
            assert state_file.exists()

    def test_save_load_roundtrip(self):
        """State should survive save/load cycle."""
        with TemporaryDirectory() as tmpdir:
            state_file = Path(tmpdir) / "cb_state.json"
            cfg = MockCBConfig(persist_state=True)

            # Create and modify state
            mgr1 = CircuitBreakerManager(
                config=cfg, initial_capital=10000.0, state_file=state_file
            )
            mgr1.state.day_start_equity = 9800.0
            mgr1.state.week_start_equity = 9500.0
            mgr1.state.peak_equity = 10500.0
            mgr1.state.halt_reason = "test halt"
            mgr1.state.halted_until = datetime(2026, 2, 1, 14, 0, 0)
            mgr1._save_state()

            # Load into new manager
            mgr2 = CircuitBreakerManager(
                config=cfg, initial_capital=10000.0, state_file=state_file
            )
            assert mgr2.state.day_start_equity == 9800.0
            assert mgr2.state.week_start_equity == 9500.0
            assert mgr2.state.peak_equity == 10500.0
            assert mgr2.state.halt_reason == "test halt"
            assert mgr2.state.halted_until is not None

    def test_load_with_trip_history(self):
        """Trip history should persist."""
        with TemporaryDirectory() as tmpdir:
            state_file = Path(tmpdir) / "cb_state.json"
            cfg = MockCBConfig(persist_state=True)

            mgr1 = CircuitBreakerManager(
                config=cfg, initial_capital=10000.0, state_file=state_file
            )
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

            mgr2 = CircuitBreakerManager(
                config=cfg, initial_capital=10000.0, state_file=state_file
            )
            assert len(mgr2.state.trip_history) == 2
            assert mgr2.state.trip_history[0]["type"] == "vix_halt"

    def test_persist_on_check(self):
        """check_all should auto-save when persist_state=True."""
        with TemporaryDirectory() as tmpdir:
            state_file = Path(tmpdir) / "cb_state.json"
            cfg = MockCBConfig(persist_state=True)
            mgr = CircuitBreakerManager(
                config=cfg, initial_capital=10000.0, state_file=state_file
            )

            mgr.check_all(equity=10500.0, vix=20.0, positions={})

            # File should exist and contain updated peak
            assert state_file.exists()
            data = json.loads(state_file.read_text(encoding="utf-8"))
            assert data["peak_equity"] == 10500.0

    def test_persist_on_trip(self):
        """Tripping a breaker should auto-save when persist_state=True."""
        with TemporaryDirectory() as tmpdir:
            state_file = Path(tmpdir) / "cb_state.json"
            cfg = MockCBConfig(
                persist_state=True,
                check_daily_loss=True,
                check_vix=False,
                check_heat=False,
            )
            mgr = CircuitBreakerManager(
                config=cfg, initial_capital=10000.0, state_file=state_file
            )
            mgr.check_all(equity=9700.0, vix=20.0, positions={})

            data = json.loads(state_file.read_text(encoding="utf-8"))
            assert data["halt_breaker"] == "daily_loss"
            assert len(data["trip_history"]) == 1


# =============================================================================
# Daily/Weekly Reset Logic
# =============================================================================


class TestResetLogic:
    """Tests for _check_reset daily and weekly equity reset."""

    def test_daily_reset_on_new_day(self):
        """Day start equity should update when crossing reset hour."""
        cfg = MockCBConfig(daily_reset_hour_utc=14)
        mgr = CircuitBreakerManager(config=cfg, initial_capital=10000.0)

        # Set day_start to yesterday
        yesterday = datetime.now() - timedelta(days=1)
        mgr.state.day_start_timestamp = yesterday
        mgr.state.day_start_equity = 9500.0

        # Simulate check at reset hour on new day
        now = datetime.now().replace(hour=14, minute=0, second=0)
        if now.date() <= yesterday.date():
            now += timedelta(days=1)
        mgr._check_reset(now, equity=10200.0)

        assert mgr.state.day_start_equity == 10200.0

    def test_no_daily_reset_same_day(self):
        """Day start should NOT reset if still same day."""
        cfg = MockCBConfig(daily_reset_hour_utc=14)
        mgr = CircuitBreakerManager(config=cfg, initial_capital=10000.0)

        now = datetime.now().replace(hour=14, minute=0)
        mgr.state.day_start_timestamp = now - timedelta(hours=1)  # Same day
        mgr.state.day_start_equity = 9500.0

        mgr._check_reset(now, equity=10200.0)
        # Should not change since same day
        assert mgr.state.day_start_equity == 9500.0

    def test_weekly_reset_on_correct_day(self):
        """Week start equity should update on weekly reset day."""
        cfg = MockCBConfig(weekly_reset_day=0)  # Monday
        mgr = CircuitBreakerManager(config=cfg, initial_capital=10000.0)

        # Set week start to 8 days ago
        eight_days_ago = datetime.now() - timedelta(days=8)
        mgr.state.week_start_timestamp = eight_days_ago
        mgr.state.week_start_equity = 9000.0

        # Find next Monday
        now = datetime.now()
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


# =============================================================================
# get_status comprehensive
# =============================================================================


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


# =============================================================================
# Next Reset Time Calculations
# =============================================================================


class TestNextResetTimes:
    """Tests for _get_next_daily_reset and _get_next_weekly_reset."""

    def test_next_daily_reset_is_tomorrow(self, manager):
        now = datetime(2026, 1, 15, 10, 0, 0)
        reset = manager._get_next_daily_reset(now)
        assert reset.date() == (now + timedelta(days=1)).date()
        assert reset.hour == 14  # default reset hour

    def test_next_weekly_reset_is_next_monday(self, manager):
        # Wednesday
        now = datetime(2026, 1, 14, 10, 0, 0)  # Wednesday
        reset = manager._get_next_weekly_reset(now)
        assert reset.weekday() == 0  # Monday

    def test_next_weekly_reset_on_monday_goes_to_next(self, manager):
        """If today is Monday, next weekly reset should be 7 days later."""
        now = datetime(2026, 1, 19, 10, 0, 0)  # Monday
        reset = manager._get_next_weekly_reset(now)
        assert reset.weekday() == 0
        assert (reset.date() - now.date()).days == 7


# =============================================================================
# update_day_start / update_week_start
# =============================================================================


class TestEquityUpdates:
    """Tests for update_day_start and update_week_start."""

    def test_update_day_start_sets_equity_and_timestamp(self, manager):
        manager.update_day_start(equity=10500.0)
        assert manager.state.day_start_equity == 10500.0
        assert manager.state.day_start_timestamp is not None

    def test_update_week_start_sets_equity_and_timestamp(self, manager):
        manager.update_week_start(equity=10800.0)
        assert manager.state.week_start_equity == 10800.0
        assert manager.state.week_start_timestamp is not None

    def test_update_day_persists_state(self):
        with TemporaryDirectory() as tmpdir:
            state_file = Path(tmpdir) / "cb_state.json"
            cfg = MockCBConfig(persist_state=True)
            mgr = CircuitBreakerManager(
                config=cfg, initial_capital=10000.0, state_file=state_file
            )
            mgr.update_day_start(equity=10200.0)

            data = json.loads(state_file.read_text(encoding="utf-8"))
            assert data["day_start_equity"] == 10200.0


# =============================================================================
# manual_reset
# =============================================================================


class TestManualReset:
    """Tests for manual_reset()."""

    def test_clears_all_halt_state(self, manager):
        manager.state.halted_until = datetime.now() + timedelta(hours=5)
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

    def test_manual_reset_allows_trading_again(self, all_checks_manager):
        """After manual reset, trading should resume."""
        # Trip max drawdown
        all_checks_manager.check_all(equity=12000.0, vix=20.0, positions={})
        all_checks_manager.check_all(equity=10000.0, vix=20.0, positions={})

        can_trade, _ = all_checks_manager.check_all(
            equity=10000.0, vix=20.0, positions={}
        )
        assert can_trade is False

        all_checks_manager.manual_reset(equity=10000.0)

        can_trade, _ = all_checks_manager.check_all(
            equity=10000.0, vix=20.0, positions={}
        )
        assert can_trade is True
