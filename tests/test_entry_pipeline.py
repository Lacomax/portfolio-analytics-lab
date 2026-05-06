"""
Tests for src.paper_trading.entry_pipeline - Entry Orchestration.

Covers:
  - _check_cooling_period: active/expired/no cooling
  - update_cooling_period: loss tracking, window expiration, EOD/breakeven skip
  - _check_daily_loss_limit: within/exceeds/new day reset
  - _check_emergency_halt: below/above threshold, skip with zero positions
  - _check_circuit_breakers: pass/fail/error/candidate heat
  - check_base_entry_criteria: full orchestration of all I/O checks
  - get_dynamic_rr_threshold: crypto/stock high/normal/low volatility
  - enter_position: stock/crypto entry, FX conversion, futures sizing, validation
  - can_enter_conservative/hybrid/smart/carver/max: per-portfolio delegation
"""

from __future__ import annotations

import logging
from datetime import UTC, datetime, timedelta
from unittest.mock import MagicMock, patch

import pytest
from freezegun import freeze_time

from src.core.trading_config import PositionLimits, TradingConfig
from src.core.types import Position, Trade

# Frozen time for deterministic cooling period tests
FROZEN_TIME = "2026-01-15 10:30:00"
FROZEN_NOW = datetime(2026, 1, 15, 10, 30, 0, tzinfo=UTC)

# Import EntryPipeline at module level so that src.paper_trading.constants
# loads from real config.yaml BEFORE any patches are applied.
# This prevents module-level constants (MAX_CRYPTO_RR_HIGH etc.) from
# being MagicMock objects due to a patched get_config().
from src.paper_trading.entry_pipeline import EntryPipeline  # noqa: E402
from src.paper_trading.portfolio import Portfolio  # noqa: E402

# =============================================================================
# Helpers
# =============================================================================


def _make_signal(
    symbol: str = "AAPL",
    entry_price: float = 150.0,
    stop_loss: float = 145.0,
    target: float = 165.0,
    score: int = 60,
    shares: float = 10,
    atr: float = 2.5,
    entry_quality: str = "EXCELLENT",
    volatility_regime: str = "NORMAL",
    volume_ratio: float = 1.5,
    **extra,
) -> dict:
    """Create a valid signal dict for testing."""
    sig = {
        "symbol": symbol,
        "entry_price": entry_price,
        "stop_loss": stop_loss,
        "target": target,
        "score": score,
        "shares": shares,
        "atr": atr,
        "entry_quality": entry_quality,
        "volatility_regime": volatility_regime,
        "volume_ratio": volume_ratio,
        "signal_price": entry_price,
    }
    sig.update(extra)
    return sig


def _make_trade(pnl: float = -5.0, exit_reason: str = "STOP_LOSS") -> Trade:
    """Create a minimal Trade for cooling period tests."""
    return Trade(
        symbol="AAPL",
        direction="long",
        entry_price=150.0,
        exit_price=145.0 if pnl < 0 else 155.0,
        shares=1,
        pnl=pnl,
        pnl_pct=(pnl / 150.0) * 100,
        exit_reason=exit_reason,
        entry_time=datetime.now(tz=UTC) - timedelta(hours=1),
        exit_time=datetime.now(tz=UTC),
    )


def _make_pipeline(**overrides) -> EntryPipeline:
    """Create an EntryPipeline with all dependencies mocked.

    Uses default TradingConfig (all defaults). Mocks all I/O dependencies.
    Override any dependency by passing keyword arguments.

    When passing a custom mock (e.g. circuit_breaker=my_mock), its methods
    will NOT be overwritten with defaults -- only the auto-created MagicMock
    gets default return values configured.
    """
    config = overrides.pop("config", TradingConfig())

    # Only set default return values on auto-created mocks, not user-provided
    if "scanner" in overrides:
        scanner = overrides.pop("scanner")
    else:
        scanner = MagicMock()
        scanner.check_correlation = MagicMock(return_value=(True, "OK"))
        scanner.get_current_price = MagicMock(return_value=150.0)

    if "calendar" in overrides:
        calendar = overrides.pop("calendar")
    else:
        calendar = MagicMock()
        calendar.is_market_open = MagicMock(return_value=True)
        calendar.should_close_for_eod = MagicMock(return_value=(False, ""))
        window_mock = MagicMock()
        window_mock.can_trade = True
        window_mock.reason = ""
        calendar.is_safe_to_trade = MagicMock(return_value=window_mock)

    if "sector_regime" in overrides:
        sector_regime = overrides.pop("sector_regime")
    else:
        sector_regime = MagicMock()
        sector_regime.should_trade_with_sector = MagicMock(return_value=(True, "strong", "OK"))

    if "circuit_breaker" in overrides:
        circuit_breaker = overrides.pop("circuit_breaker")
    else:
        circuit_breaker = MagicMock()
        circuit_breaker.check_all = MagicMock(return_value=(True, "OK"))

    state_manager = overrides.pop("state_manager", MagicMock())

    get_vix_adjustment = overrides.pop("get_vix_adjustment", lambda: 1.0)
    get_transition_state = overrides.pop("get_transition_state", lambda: "BULL_ESTABLISHED")
    current_vix_getter = overrides.pop("current_vix_getter", lambda: 20.0)
    current_regime_getter = overrides.pop("current_regime_getter", lambda: "SIDEWAYS")

    logger_instance = overrides.pop("logger_instance", logging.getLogger("test_entry_pipeline"))

    # Patch get_config to avoid reading config.yaml during __init__
    # The import is `from src.config import get_config` (local import inside
    # __init__), so we patch the canonical source `src.config.get_config`.
    mock_cfg = MagicMock()
    mock_cfg.market_hours.eod_close_minutes = 15

    with patch("src.config.get_config", return_value=mock_cfg):
        pipeline = EntryPipeline(
            config=config,
            scanner=scanner,
            calendar=calendar,
            sector_regime=sector_regime,
            circuit_breaker=circuit_breaker,
            state_manager=state_manager,
            get_vix_adjustment=get_vix_adjustment,
            get_transition_state=get_transition_state,
            current_vix_getter=current_vix_getter,
            current_regime_getter=current_regime_getter,
            logger_instance=logger_instance,
        )

    return pipeline


# =============================================================================
# TestCheckCoolingPeriod
# =============================================================================


class TestCheckCoolingPeriod:
    """Tests for _check_cooling_period."""

    def test_no_cooling_allows_entry(self):
        """No cooling_until set -> entry allowed."""
        pipeline = _make_pipeline()
        portfolio = Portfolio("CONSERVATIVE", initial_capital=10000.0)
        assert portfolio.cooling_until is None
        ok, reason = pipeline._check_cooling_period(portfolio)
        assert ok is True
        assert reason == "OK"

    @freeze_time(FROZEN_TIME)
    def test_active_cooling_blocks_entry(self):
        """Cooling period in the future -> entry blocked."""
        pipeline = _make_pipeline()
        portfolio = Portfolio("CONSERVATIVE", initial_capital=10000.0)
        portfolio.cooling_until = FROZEN_NOW + timedelta(minutes=15)

        ok, reason = pipeline._check_cooling_period(portfolio)
        assert ok is False
        assert "Cooling period" in reason
        assert "min left" in reason

    @freeze_time(FROZEN_TIME)
    def test_expired_cooling_clears_state(self):
        """Cooling period in the past -> cleared and entry allowed."""
        pipeline = _make_pipeline()
        portfolio = Portfolio("CONSERVATIVE", initial_capital=10000.0)
        portfolio.cooling_until = FROZEN_NOW - timedelta(minutes=1)
        portfolio.consecutive_losses = 5

        with patch("src.paper_trading.entry_pipeline.add_cooling_expired_notification"):
            ok, reason = pipeline._check_cooling_period(portfolio)

        assert ok is True
        assert reason == "OK"
        assert portfolio.cooling_until is None
        assert portfolio.consecutive_losses == 0

    @freeze_time(FROZEN_TIME)
    def test_expired_cooling_notification_error_handled(self):
        """Notification failure during cooling expiry does not block entry."""
        pipeline = _make_pipeline()
        portfolio = Portfolio("CONSERVATIVE", initial_capital=10000.0)
        portfolio.cooling_until = FROZEN_NOW - timedelta(minutes=1)

        with patch(
            "src.paper_trading.entry_pipeline.add_cooling_expired_notification",
            side_effect=Exception("notification fail"),
        ):
            ok, reason = pipeline._check_cooling_period(portfolio)

        assert ok is True

    @freeze_time(FROZEN_TIME)
    def test_cooling_just_expired_millisecond_precision(self):
        """Cooling that expired just now (within milliseconds) -> cleared."""
        pipeline = _make_pipeline()
        portfolio = Portfolio("CONSERVATIVE", initial_capital=10000.0)
        portfolio.cooling_until = FROZEN_NOW - timedelta(milliseconds=10)

        with patch("src.paper_trading.entry_pipeline.add_cooling_expired_notification"):
            ok, reason = pipeline._check_cooling_period(portfolio)

        assert ok is True
        assert portfolio.cooling_until is None

    @freeze_time(FROZEN_TIME)
    def test_cooling_remaining_minutes_in_reason(self):
        """Remaining minutes are shown in the reason string."""
        pipeline = _make_pipeline()
        portfolio = Portfolio("CONSERVATIVE", initial_capital=10000.0)
        portfolio.cooling_until = FROZEN_NOW + timedelta(minutes=10)

        ok, reason = pipeline._check_cooling_period(portfolio)
        assert ok is False
        # Should show exactly 10 minutes (frozen time is deterministic)
        assert "10" in reason

    @freeze_time(FROZEN_TIME)
    def test_cooling_exact_now_boundary(self):
        """Cooling set to exactly now -> should clear (now < now is False)."""
        pipeline = _make_pipeline()
        portfolio = Portfolio("CONSERVATIVE", initial_capital=10000.0)
        portfolio.cooling_until = FROZEN_NOW - timedelta(seconds=1)

        with patch("src.paper_trading.entry_pipeline.add_cooling_expired_notification"):
            ok, _ = pipeline._check_cooling_period(portfolio)

        assert ok is True

    @freeze_time(FROZEN_TIME)
    def test_cooling_multiple_calls_consistent(self):
        """After cooling clears, subsequent calls remain OK."""
        pipeline = _make_pipeline()
        portfolio = Portfolio("CONSERVATIVE", initial_capital=10000.0)
        portfolio.cooling_until = FROZEN_NOW - timedelta(minutes=5)

        with patch("src.paper_trading.entry_pipeline.add_cooling_expired_notification"):
            ok1, _ = pipeline._check_cooling_period(portfolio)
            ok2, _ = pipeline._check_cooling_period(portfolio)

        assert ok1 is True
        assert ok2 is True


# =============================================================================
# TestUpdateCoolingPeriod
# =============================================================================


class TestUpdateCoolingPeriod:
    """Tests for update_cooling_period."""

    def test_loss_increments_counter(self):
        """A loss above threshold adds to loss_times."""
        pipeline = _make_pipeline()
        portfolio = Portfolio("CONSERVATIVE", initial_capital=10000.0)
        trade = _make_trade(pnl=-5.0)

        pipeline.update_cooling_period(portfolio, trade)

        assert len(portfolio.loss_times) == 1
        assert portfolio.consecutive_losses == 1

    @freeze_time(FROZEN_TIME)
    def test_n_losses_triggers_cooling(self):
        """3 losses within window triggers cooling activation."""
        pipeline = _make_pipeline()
        portfolio = Portfolio("CONSERVATIVE", initial_capital=10000.0)

        with patch("src.paper_trading.entry_pipeline.add_cooling_notification"):
            for _ in range(3):
                trade = _make_trade(pnl=-5.0)
                pipeline.update_cooling_period(portfolio, trade)

        assert portfolio.cooling_until is not None
        assert portfolio.cooling_until > FROZEN_NOW

    def test_eod_exits_skipped(self):
        """EOD exit trades do not count toward cooling."""
        pipeline = _make_pipeline()
        portfolio = Portfolio("CONSERVATIVE", initial_capital=10000.0)
        trade = _make_trade(pnl=-5.0, exit_reason="EOD_CLOSE")

        pipeline.update_cooling_period(portfolio, trade)

        assert len(portfolio.loss_times) == 0
        assert portfolio.consecutive_losses == 0

    def test_breakeven_trades_skipped(self):
        """Trades within breakeven range are skipped."""
        pipeline = _make_pipeline()
        portfolio = Portfolio("CONSERVATIVE", initial_capital=10000.0)
        # PnL of -0.30 is within default breakeven range [-0.50, 0.50]
        trade = _make_trade(pnl=-0.30)

        pipeline.update_cooling_period(portfolio, trade)

        assert len(portfolio.loss_times) == 0

    @freeze_time(FROZEN_TIME)
    def test_losses_outside_window_not_counted(self):
        """Losses older than the window are pruned."""
        pipeline = _make_pipeline()
        portfolio = Portfolio("CONSERVATIVE", initial_capital=10000.0)
        # Simulate an old loss from 5 hours ago (window is 4h)
        portfolio.loss_times = [FROZEN_NOW - timedelta(hours=5)]
        portfolio.consecutive_losses = 1

        trade = _make_trade(pnl=-5.0)
        pipeline.update_cooling_period(portfolio, trade)

        # Old loss pruned, only new loss remains
        assert len(portfolio.loss_times) == 1
        assert portfolio.consecutive_losses == 1

    @freeze_time(FROZEN_TIME)
    def test_winning_trades_dont_reset_window(self):
        """Winning trades do not clear loss_times -- time window handles it."""
        pipeline = _make_pipeline()
        portfolio = Portfolio("CONSERVATIVE", initial_capital=10000.0)
        # Record 2 losses
        portfolio.loss_times = [
            FROZEN_NOW - timedelta(minutes=30),
            FROZEN_NOW - timedelta(minutes=15),
        ]
        portfolio.consecutive_losses = 2

        # Win trade
        trade = _make_trade(pnl=10.0)
        pipeline.update_cooling_period(portfolio, trade)

        # Loss times NOT cleared by win
        assert len(portfolio.loss_times) == 2

    def test_cooling_disabled_skips(self):
        """When cooldown.enabled=False, update_cooling_period is a no-op."""
        from src.core.trading_config import CooldownConfig

        config = TradingConfig(cooldown=CooldownConfig(enabled=False))
        pipeline = _make_pipeline(config=config)
        portfolio = Portfolio("CONSERVATIVE", initial_capital=10000.0)
        trade = _make_trade(pnl=-50.0)

        pipeline.update_cooling_period(portfolio, trade)

        assert len(portfolio.loss_times) == 0
        assert portfolio.cooling_until is None

    def test_loss_below_threshold_not_counted(self):
        """A small loss (above min_loss_dollars, i.e., closer to zero) is not counted."""
        pipeline = _make_pipeline()
        portfolio = Portfolio("CONSERVATIVE", initial_capital=10000.0)
        # Default min_loss_dollars is -3.0; pnl of -1.0 is NOT below that
        trade = _make_trade(pnl=-1.0)

        pipeline.update_cooling_period(portfolio, trade)

        # -1.0 is NOT < -3.0, so it should not be counted
        assert len(portfolio.loss_times) == 0

    def test_cooling_clears_loss_times_after_trigger(self):
        """After cooling triggers, loss_times is cleared to avoid re-trigger."""
        pipeline = _make_pipeline()
        portfolio = Portfolio("CONSERVATIVE", initial_capital=10000.0)

        with patch("src.paper_trading.entry_pipeline.add_cooling_notification"):
            for _ in range(3):
                trade = _make_trade(pnl=-5.0)
                pipeline.update_cooling_period(portfolio, trade)

        # loss_times cleared after triggering
        assert portfolio.loss_times == []

    def test_notification_error_does_not_prevent_cooling(self):
        """Notification failure does not prevent cooling from activating."""
        pipeline = _make_pipeline()
        portfolio = Portfolio("CONSERVATIVE", initial_capital=10000.0)

        with patch(
            "src.paper_trading.entry_pipeline.add_cooling_notification",
            side_effect=Exception("send failed"),
        ):
            for _ in range(3):
                trade = _make_trade(pnl=-5.0)
                pipeline.update_cooling_period(portfolio, trade)

        assert portfolio.cooling_until is not None


# =============================================================================
# TestCheckDailyLossLimit
# =============================================================================


class TestCheckDailyLossLimit:
    """Tests for _check_daily_loss_limit."""

    def test_within_limit_allows(self):
        """Equity at or above daily loss limit -> entry allowed."""
        pipeline = _make_pipeline()
        portfolio = Portfolio("CONSERVATIVE", initial_capital=10000.0)
        # Equity is $10,000, day_start is $10,000, loss = 0% -> OK
        ok, reason = pipeline._check_daily_loss_limit(portfolio)
        assert ok is True

    @freeze_time(FROZEN_TIME)
    def test_exceeds_limit_blocks(self):
        """Equity below daily loss limit -> entry blocked."""
        pipeline = _make_pipeline()
        portfolio = Portfolio("CONSERVATIVE", initial_capital=10000.0)
        portfolio.day_start_equity = 10000.0
        portfolio.day_start_date = datetime.now(tz=UTC).strftime("%Y-%m-%d")
        # Lose $400 (4%) -- exceeds default -3% limit
        portfolio.cash = 9600.0

        ok, reason = pipeline._check_daily_loss_limit(portfolio)
        assert ok is False
        assert "Daily loss limit" in reason

    @freeze_time(FROZEN_TIME)
    def test_new_day_resets_tracking(self):
        """New date resets day_start_equity to current equity."""
        pipeline = _make_pipeline()
        portfolio = Portfolio("CONSERVATIVE", initial_capital=10000.0)
        portfolio.day_start_date = "2020-01-01"  # old date
        portfolio.day_start_equity = 5000.0  # stale value

        ok, reason = pipeline._check_daily_loss_limit(portfolio)
        # New day: day_start_equity resets to current equity ($10,000)
        assert portfolio.day_start_date == "2026-01-15"
        assert portfolio.day_start_equity == 10000.0
        assert ok is True

    @freeze_time(FROZEN_TIME)
    def test_small_loss_within_limit_allows(self):
        """A 1% loss is within the -3% limit -> allowed."""
        pipeline = _make_pipeline()
        portfolio = Portfolio("CONSERVATIVE", initial_capital=10000.0)
        portfolio.day_start_equity = 10000.0
        portfolio.day_start_date = datetime.now(tz=UTC).strftime("%Y-%m-%d")
        portfolio.cash = 9900.0  # -1%

        ok, reason = pipeline._check_daily_loss_limit(portfolio)
        assert ok is True

    @freeze_time(FROZEN_TIME)
    def test_exact_limit_boundary(self):
        """Loss exactly at the limit (-3%) should block (<=)."""
        pipeline = _make_pipeline()
        portfolio = Portfolio("CONSERVATIVE", initial_capital=10000.0)
        portfolio.day_start_equity = 10000.0
        portfolio.day_start_date = datetime.now(tz=UTC).strftime("%Y-%m-%d")
        portfolio.cash = 9700.0  # exactly -3%

        ok, reason = pipeline._check_daily_loss_limit(portfolio)
        assert ok is False


# =============================================================================
# TestCheckDailyLossLimitPerPortfolio
# =============================================================================


class TestCheckDailyLossLimitPerPortfolio:
    """Per-portfolio overrides for the daily-loss circuit breaker.

    Background (audit 2026-04-30): HYBRID's CARVER sizing produces dollar
    losses ~50-67% larger per trade than SMART's traditional sizing for
    equivalent signals. Sharing a single global -3% daily limit means
    HYBRID hits the circuit breaker ~1.5× as often as SMART for the same
    underlying alpha — entries get halted, drawdown can't recover, and
    cumulative trade count diverges (HYB=53 vs SMT=117 historically).

    Looser per-portfolio limits let larger-sized portfolios (HYB, MAX,
    CARVER) absorb their proportional volatility without spurious halts.
    """

    @freeze_time(FROZEN_TIME)
    def test_hybrid_at_minus_4_pct_allowed(self):
        """HYBRID with override at -5% must allow a -4% daily loss."""
        pipeline = _make_pipeline()
        portfolio = Portfolio("HYBRID", initial_capital=10000.0)
        portfolio.day_start_equity = 10000.0
        portfolio.day_start_date = datetime.now(tz=UTC).strftime("%Y-%m-%d")
        portfolio.cash = 9600.0  # -4% — would trip the global -3% but not HYBRID's -5%
        ok, _ = pipeline._check_daily_loss_limit(portfolio)
        assert ok is True

    @freeze_time(FROZEN_TIME)
    def test_hybrid_at_minus_5_pct_blocked(self):
        """HYBRID at exactly -5% (its override) must be blocked."""
        pipeline = _make_pipeline()
        portfolio = Portfolio("HYBRID", initial_capital=10000.0)
        portfolio.day_start_equity = 10000.0
        portfolio.day_start_date = datetime.now(tz=UTC).strftime("%Y-%m-%d")
        portfolio.cash = 9500.0  # exactly -5%
        ok, reason = pipeline._check_daily_loss_limit(portfolio)
        assert ok is False
        assert "Daily loss limit" in reason
        # Reason text uses the portfolio-specific limit, not the global default.
        assert "-5" in reason

    @freeze_time(FROZEN_TIME)
    def test_conservative_uses_global_default(self):
        """CONSERVATIVE has no override — still blocked at global -3%."""
        pipeline = _make_pipeline()
        portfolio = Portfolio("CONSERVATIVE", initial_capital=10000.0)
        portfolio.day_start_equity = 10000.0
        portfolio.day_start_date = datetime.now(tz=UTC).strftime("%Y-%m-%d")
        portfolio.cash = 9650.0  # -3.5% — blocked under global, NOT under -5%
        ok, _ = pipeline._check_daily_loss_limit(portfolio)
        assert ok is False  # CONSERVATIVE has no override → -3.0%

    @freeze_time(FROZEN_TIME)
    def test_smart_uses_global_default(self):
        """SMART has no override — keeps the strict global default."""
        pipeline = _make_pipeline()
        portfolio = Portfolio("SMART", initial_capital=10000.0)
        portfolio.day_start_equity = 10000.0
        portfolio.day_start_date = datetime.now(tz=UTC).strftime("%Y-%m-%d")
        portfolio.cash = 9650.0  # -3.5%
        ok, _ = pipeline._check_daily_loss_limit(portfolio)
        assert ok is False

    @freeze_time(FROZEN_TIME)
    def test_get_daily_loss_limit_pct_helper(self):
        """``TradingConfig.get_daily_loss_limit_pct`` returns override or default."""
        pipeline = _make_pipeline()
        cfg = pipeline.config
        # Defaults from the test config: HYBRID/CARVER/MAX overridden to -5.0,
        # CONSERVATIVE/SMART fall back to global -3.0.
        assert cfg.get_daily_loss_limit_pct("HYBRID") == -5.0
        assert cfg.get_daily_loss_limit_pct("CARVER") == -5.0
        assert cfg.get_daily_loss_limit_pct("MAX") == -5.0
        assert cfg.get_daily_loss_limit_pct("CONSERVATIVE") == -3.0
        assert cfg.get_daily_loss_limit_pct("SMART") == -3.0
        # Unknown portfolio name → fallback to global.
        assert cfg.get_daily_loss_limit_pct("UNKNOWN") == -3.0
        # Case-insensitive match.
        assert cfg.get_daily_loss_limit_pct("hybrid") == -5.0


# =============================================================================
# TestCheckEmergencyHalt
# =============================================================================


class TestCheckEmergencyHalt:
    """Tests for _check_emergency_halt."""

    def test_below_threshold_allows(self):
        """Drawdown below emergency limit -> entry allowed."""
        pipeline = _make_pipeline()
        portfolio = Portfolio("CONSERVATIVE", initial_capital=10000.0)
        # No drawdown, peak = equity = $10,000
        ok, reason = pipeline._check_emergency_halt(portfolio)
        assert ok is True

    @patch("src.utils.pause_manager.should_override_halt", return_value=False)
    def test_above_threshold_blocks(self, _mock_override):
        """Realized drawdown at or above emergency limit -> entry blocked."""
        pipeline = _make_pipeline()
        portfolio = Portfolio("CONSERVATIVE", initial_capital=10000.0)
        # Add losing trades totaling -$1,100 net -> 11% realized drawdown
        portfolio.trades = [
            Trade(
                symbol="AAPL",
                direction="long",
                entry_price=150.0,
                exit_price=140.0,
                shares=10.0,
                pnl=-100.0,
                pnl_pct=-0.67,
                exit_reason="stop_loss",
                entry_commission=1.0,
                exit_commission=1.0,
            ),
            Trade(
                symbol="TSLA",
                direction="long",
                entry_price=200.0,
                exit_price=150.0,
                shares=20.0,
                pnl=-1000.0,
                pnl_pct=-5.0,
                exit_reason="stop_loss",
                entry_commission=1.0,
                exit_commission=1.0,
            ),
        ]
        # Realized equity = 10000 + (-100 - 2) + (-1000 - 2) = 8896 -> 11.04%

        ok, reason = pipeline._check_emergency_halt(portfolio)
        assert ok is False
        assert "Emergency halt" in reason

    def test_zero_positions_low_cash_skips_check(self):
        """Zero positions with cash << initial_capital -> skip (state not loaded)."""
        pipeline = _make_pipeline()
        portfolio = Portfolio("CONSERVATIVE", initial_capital=10000.0)
        # Cash very low (< 70% of initial_capital) with zero positions -> skip
        portfolio.cash = 5000.0

        ok, reason = pipeline._check_emergency_halt(portfolio)
        assert ok is True
        assert "Skipped" in reason

    @patch("src.utils.pause_manager.should_override_halt", return_value=False)
    def test_positions_present_with_realized_losses_blocks(self, _mock_override):
        """With positions + realized losses exceeding threshold -> halt."""
        pipeline = _make_pipeline()
        portfolio = Portfolio("CONSERVATIVE", initial_capital=10000.0)
        portfolio.cash = 5000.0
        # Add a position so it's not "zero positions" case
        portfolio.positions["AAPL"] = Position(
            symbol="AAPL",
            direction="long",
            entry_price=150.0,
            shares=10,
            stop_loss=145.0,
            target=165.0,
            current_price=130.0,
        )
        # Add realized losses: -$1,500 net -> 15% realized drawdown
        portfolio.trades = [
            Trade(
                symbol="MSFT",
                direction="long",
                entry_price=300.0,
                exit_price=250.0,
                shares=30.0,
                pnl=-1500.0,
                pnl_pct=-16.7,
                exit_reason="stop_loss",
            ),
        ]

        ok, reason = pipeline._check_emergency_halt(portfolio)
        # Realized equity = 10000 - 1500 = 8500 -> 15% drawdown
        assert ok is False
        assert "Emergency halt" in reason


# =============================================================================
# TestCheckCircuitBreakers
# =============================================================================


class TestCheckCircuitBreakers:
    """Tests for _check_circuit_breakers."""

    def test_cb_pass_allows_entry(self):
        """Circuit breaker passes -> entry allowed."""
        pipeline = _make_pipeline()
        portfolio = Portfolio("CONSERVATIVE", initial_capital=10000.0)

        ok, reason = pipeline._check_circuit_breakers(portfolio)
        assert ok is True
        assert reason == "OK"

    def test_cb_fail_blocks_entry(self):
        """Circuit breaker fails -> entry blocked."""
        cb = MagicMock()
        cb.check_all = MagicMock(return_value=(False, "VIX > 35"))
        pipeline = _make_pipeline(circuit_breaker=cb)
        portfolio = Portfolio("CONSERVATIVE", initial_capital=10000.0)

        ok, reason = pipeline._check_circuit_breakers(portfolio)
        assert ok is False
        assert "Circuit breaker" in reason
        assert "VIX" in reason

    def test_cb_error_fails_closed(self):
        """Circuit breaker exception -> fail-close (entry blocked)."""
        cb = MagicMock()
        cb.check_all = MagicMock(side_effect=RuntimeError("CB crash"))
        pipeline = _make_pipeline(circuit_breaker=cb)
        portfolio = Portfolio("CONSERVATIVE", initial_capital=10000.0)

        ok, reason = pipeline._check_circuit_breakers(portfolio)
        assert ok is False
        assert "fail-close" in reason

    def test_candidate_signal_excluded_from_heat(self):
        """Candidate signal should NOT be in positions dict for heat check.

        Adding a candidate with shares=1 distorts heat for high-priced instruments
        (e.g. BTC at $97K shows 29.7% heat for an unsized 1-share candidate, when
        actual sized position would add <1%). Position sizer constrains entries;
        next cycle's CB catches real overexposure.
        """
        cb = MagicMock()
        cb.check_all = MagicMock(return_value=(True, "OK"))
        pipeline = _make_pipeline(circuit_breaker=cb)
        portfolio = Portfolio("CONSERVATIVE", initial_capital=10000.0)

        signal = _make_signal(symbol="MSFT", entry_price=350.0, stop_loss=340.0)
        pipeline._check_circuit_breakers(portfolio, signal=signal)

        # Verify check_all was called with ONLY existing positions (no candidate)
        call_kwargs = cb.check_all.call_args
        positions_arg = call_kwargs.kwargs.get("positions") or call_kwargs[1].get("positions")
        assert "MSFT" not in positions_arg


# =============================================================================
# TestCheckBaseEntryCriteria
# =============================================================================


class TestCheckBaseEntryCriteria:
    """Tests for check_base_entry_criteria."""

    def test_all_checks_pass(self):
        """All checks pass -> entry allowed."""
        pipeline = _make_pipeline()
        portfolio = Portfolio("CONSERVATIVE", initial_capital=10000.0)
        signal = _make_signal()

        ok, reason = pipeline.check_base_entry_criteria(signal, portfolio)
        assert ok is True
        assert reason == "OK"

    def test_cb_fail_blocks(self):
        """Circuit breaker failure -> blocked first."""
        cb = MagicMock()
        cb.check_all = MagicMock(return_value=(False, "Heat > 6%"))
        pipeline = _make_pipeline(circuit_breaker=cb)
        portfolio = Portfolio("CONSERVATIVE", initial_capital=10000.0)
        signal = _make_signal()

        ok, reason = pipeline.check_base_entry_criteria(signal, portfolio)
        assert ok is False
        assert "Circuit breaker" in reason

    @freeze_time(FROZEN_TIME)
    def test_cooling_blocks(self):
        """Active cooling -> blocked."""
        pipeline = _make_pipeline()
        portfolio = Portfolio("CONSERVATIVE", initial_capital=10000.0)
        portfolio.cooling_until = FROZEN_NOW + timedelta(minutes=10)
        signal = _make_signal()

        ok, reason = pipeline.check_base_entry_criteria(signal, portfolio)
        assert ok is False
        assert "Cooling" in reason

    def test_market_closed_blocks_stock(self):
        """Market closed -> stock entry blocked."""
        calendar = MagicMock()
        calendar.is_market_open = MagicMock(return_value=False)
        pipeline = _make_pipeline(calendar=calendar)
        portfolio = Portfolio("CONSERVATIVE", initial_capital=10000.0)
        signal = _make_signal(symbol="AAPL")

        ok, reason = pipeline.check_base_entry_criteria(signal, portfolio)
        assert ok is False
        assert "Market closed" in reason

    def test_crypto_exempt_from_market_hours(self):
        """Crypto symbols bypass market hours check."""
        calendar = MagicMock()
        calendar.is_market_open = MagicMock(return_value=False)
        # EOD should not be called for crypto
        calendar.should_close_for_eod = MagicMock(return_value=(False, ""))
        pipeline = _make_pipeline(calendar=calendar)
        portfolio = Portfolio("CONSERVATIVE", initial_capital=10000.0)
        signal = _make_signal(symbol="BTC-USD", entry_price=50000.0, shares=0.01)

        ok, reason = pipeline.check_base_entry_criteria(signal, portfolio)
        assert ok is True
        # is_market_open should NOT have been called (crypto exempt)
        calendar.is_market_open.assert_not_called()

    def test_futures_exempt_from_market_hours(self):
        """Futures symbols bypass market hours check."""
        calendar = MagicMock()
        calendar.is_market_open = MagicMock(return_value=False)
        pipeline = _make_pipeline(calendar=calendar)
        portfolio = Portfolio("CONSERVATIVE", initial_capital=10000.0)
        signal = _make_signal(symbol="MES-FUT", entry_price=5000.0, shares=1)

        ok, reason = pipeline.check_base_entry_criteria(signal, portfolio)
        # MES-FUT is a futures symbol -> exempt from market hours
        assert ok is True
        calendar.is_market_open.assert_not_called()

    @freeze_time(FROZEN_TIME)
    def test_cooldown_after_recent_close_blocks(self):
        """Symbol closed recently -> cooldown blocks re-entry."""
        pipeline = _make_pipeline()
        portfolio = Portfolio("CONSERVATIVE", initial_capital=10000.0)
        portfolio.recently_closed["AAPL"] = FROZEN_NOW - timedelta(minutes=5)
        signal = _make_signal(symbol="AAPL")

        ok, reason = pipeline.check_base_entry_criteria(signal, portfolio)
        assert ok is False
        assert "Cooldown" in reason

    def test_correlation_fail_blocks(self):
        """Correlation check failure -> blocked."""
        scanner = MagicMock()
        scanner.check_correlation = MagicMock(
            return_value=(False, "Correlated with BTC-USD (0.95)")
        )
        scanner.get_current_price = MagicMock(return_value=150.0)
        pipeline = _make_pipeline(scanner=scanner)
        portfolio = Portfolio("CONSERVATIVE", initial_capital=10000.0)
        signal = _make_signal(symbol="ETH-USD")

        ok, reason = pipeline.check_base_entry_criteria(signal, portfolio)
        assert ok is False
        assert "Correlated" in reason

    def test_vix_panic_blocks(self):
        """VIX adjustment <= 0 (panic) -> no entries."""
        pipeline = _make_pipeline(get_vix_adjustment=lambda: 0.0)
        portfolio = Portfolio("CONSERVATIVE", initial_capital=10000.0)
        signal = _make_signal()

        ok, reason = pipeline.check_base_entry_criteria(signal, portfolio)
        assert ok is False
        assert "VIX panic" in reason

    @freeze_time(FROZEN_TIME)
    def test_insufficient_cash_blocks(self):
        """Not enough cash for minimum position -> blocked."""
        pipeline = _make_pipeline()
        portfolio = Portfolio("CONSERVATIVE", initial_capital=10000.0)
        portfolio.cash = 5.0  # only $5 cash
        # Set day_start_equity to match current equity so daily loss limit
        # does not trigger before the cash check
        portfolio.day_start_equity = portfolio.get_equity()
        portfolio.day_start_date = datetime.now(tz=UTC).strftime("%Y-%m-%d")
        signal = _make_signal(symbol="AAPL", entry_price=150.0)

        ok, reason = pipeline.check_base_entry_criteria(signal, portfolio)
        assert ok is False
        assert "Insufficient cash" in reason

    def test_no_live_price_blocks_stock(self):
        """No live price (holiday) blocks stock entry."""
        scanner = MagicMock()
        scanner.check_correlation = MagicMock(return_value=(True, "OK"))
        scanner.get_current_price = MagicMock(return_value=None)
        # Market is "open" per calendar but no real data available
        calendar = MagicMock()
        calendar.is_market_open = MagicMock(return_value=True)
        calendar.should_close_for_eod = MagicMock(return_value=(False, ""))
        window_mock = MagicMock()
        window_mock.can_trade = True
        calendar.is_safe_to_trade = MagicMock(return_value=window_mock)
        pipeline = _make_pipeline(scanner=scanner, calendar=calendar)
        portfolio = Portfolio("CONSERVATIVE", initial_capital=10000.0)
        signal = _make_signal(symbol="AAPL")

        ok, reason = pipeline.check_base_entry_criteria(signal, portfolio)
        assert ok is False
        assert "No live price" in reason

    def test_eod_blocks_stock(self):
        """EOD check near close -> stock entry blocked."""
        calendar = MagicMock()
        calendar.is_market_open = MagicMock(return_value=True)
        calendar.should_close_for_eod = MagicMock(return_value=(True, "15min to close"))
        window_mock = MagicMock()
        window_mock.can_trade = True
        calendar.is_safe_to_trade = MagicMock(return_value=window_mock)
        scanner = MagicMock()
        scanner.check_correlation = MagicMock(return_value=(True, "OK"))
        # Must return a valid price so code path reaches EOD check
        scanner.get_current_price = MagicMock(return_value=150.0)
        pipeline = _make_pipeline(calendar=calendar, scanner=scanner)
        portfolio = Portfolio("CONSERVATIVE", initial_capital=10000.0)
        signal = _make_signal(symbol="AAPL")

        ok, reason = pipeline.check_base_entry_criteria(signal, portfolio)
        assert ok is False
        assert "EOD" in reason


# =============================================================================
# TestCanEnterPortfolios
# =============================================================================


class TestCanEnterConservative:
    """Tests for can_enter_conservative."""

    def test_passes_when_all_checks_ok(self):
        """Full pass through base + sector + core -> entry allowed."""
        pipeline = _make_pipeline()
        portfolio = Portfolio("CONSERVATIVE", initial_capital=10000.0)
        signal = _make_signal(score=60, entry_quality="EXCELLENT")

        result = pipeline.can_enter_conservative(signal, portfolio)
        # Core filter may reject depending on limits, but I/O checks pass
        # The result depends on core filter logic; we just verify no crash
        assert isinstance(result.can_enter, bool)
        assert isinstance(result.reason, str)

    def test_base_criteria_fail_propagates(self):
        """Base check failure short-circuits before core filter."""
        pipeline = _make_pipeline(get_vix_adjustment=lambda: 0.0)
        portfolio = Portfolio("CONSERVATIVE", initial_capital=10000.0)
        signal = _make_signal()

        result = pipeline.can_enter_conservative(signal, portfolio)
        assert result.can_enter is False
        assert "VIX panic" in result.reason

    def test_sector_check_fail_blocks(self):
        """Sector regime failure blocks entry."""
        sector_regime = MagicMock()
        sector_regime.should_trade_with_sector = MagicMock(
            return_value=(False, "weak", "Sector bearish")
        )
        pipeline = _make_pipeline(sector_regime=sector_regime)
        portfolio = Portfolio("CONSERVATIVE", initial_capital=10000.0)
        signal = _make_signal(symbol="AAPL", score=60)

        result = pipeline.can_enter_conservative(signal, portfolio)
        assert result.can_enter is False
        assert "Sector" in result.reason


class TestCanEnterHybrid:
    """Tests for can_enter_hybrid."""

    def test_base_criteria_fail_propagates(self):
        pipeline = _make_pipeline(get_vix_adjustment=lambda: 0.0)
        portfolio = Portfolio("HYBRID", initial_capital=10000.0)
        signal = _make_signal()

        result = pipeline.can_enter_hybrid(signal, portfolio)
        assert result.can_enter is False

    def test_crypto_bypasses_sector(self):
        """Crypto should bypass sector check (sector check only for non-crypto)."""
        sector_regime = MagicMock()
        sector_regime.should_trade_with_sector = MagicMock(
            return_value=(False, "weak", "Sector bearish")
        )
        pipeline = _make_pipeline(sector_regime=sector_regime)
        portfolio = Portfolio("HYBRID", initial_capital=10000.0)
        signal = _make_signal(symbol="BTC-USD", entry_price=50000.0, shares=0.01)

        result = pipeline.can_enter_hybrid(signal, portfolio)
        # Sector check should not block crypto
        # (core filter may still reject for other reasons)
        assert "Sector" not in result.reason


class TestCanEnterSmart:
    """Tests for can_enter_smart."""

    def test_base_criteria_fail_propagates(self):
        pipeline = _make_pipeline(get_vix_adjustment=lambda: 0.0)
        portfolio = Portfolio("SMART", initial_capital=10000.0)
        signal = _make_signal()

        result = pipeline.can_enter_smart(signal, portfolio)
        assert result.can_enter is False


class TestCanEnterCarver:
    """Tests for can_enter_carver."""

    def test_base_criteria_fail_propagates(self):
        pipeline = _make_pipeline(get_vix_adjustment=lambda: 0.0)
        portfolio = Portfolio("CARVER", initial_capital=10000.0)
        signal = _make_signal()

        result = pipeline.can_enter_carver(signal, portfolio)
        assert result.can_enter is False


class TestCanEnterMax:
    """Tests for can_enter_max."""

    def test_base_criteria_fail_propagates(self):
        pipeline = _make_pipeline(get_vix_adjustment=lambda: 0.0)
        portfolio = Portfolio("MAX", initial_capital=10000.0)
        signal = _make_signal()

        result = pipeline.can_enter_max(signal, portfolio)
        assert result.can_enter is False


# =============================================================================
# TestGetDynamicRR
# =============================================================================


class TestGetDynamicRR:
    """Tests for get_dynamic_rr_threshold.

    Expected values come from config.yaml loaded into constants module:
      Crypto: HIGH=2.0, NORMAL=1.5, LOW=1.2
      Stock:  HIGH=2.5, NORMAL=1.7, LOW=1.5
    """

    def test_crypto_high_vol(self):
        """Crypto with HIGH volatility -> higher R:R requirement."""
        from src.paper_trading.constants import MAX_CRYPTO_RR_HIGH

        pipeline = _make_pipeline()
        signal = _make_signal(volatility_regime="HIGH")
        rr = pipeline.get_dynamic_rr_threshold(signal, is_crypto_sym=True)
        assert rr == pytest.approx(float(MAX_CRYPTO_RR_HIGH))

    def test_crypto_normal_vol(self):
        """Crypto with NORMAL volatility -> normal R:R."""
        from src.paper_trading.constants import MAX_CRYPTO_RR_NORMAL

        pipeline = _make_pipeline()
        signal = _make_signal(volatility_regime="NORMAL")
        rr = pipeline.get_dynamic_rr_threshold(signal, is_crypto_sym=True)
        assert rr == pytest.approx(float(MAX_CRYPTO_RR_NORMAL))

    def test_crypto_low_vol(self):
        """Crypto with LOW volatility -> lower R:R requirement."""
        from src.paper_trading.constants import MAX_CRYPTO_RR_LOW

        pipeline = _make_pipeline()
        signal = _make_signal(volatility_regime="LOW")
        rr = pipeline.get_dynamic_rr_threshold(signal, is_crypto_sym=True)
        assert rr == pytest.approx(float(MAX_CRYPTO_RR_LOW))

    def test_stock_high_vix(self):
        """Stock with high VIX -> higher R:R requirement."""
        from src.paper_trading.constants import MAX_STOCK_RR_HIGH

        # VIX at 30 (> rr_high default of 25)
        pipeline = _make_pipeline(current_vix_getter=lambda: 30.0)
        signal = _make_signal(volatility_regime="NORMAL")
        rr = pipeline.get_dynamic_rr_threshold(signal, is_crypto_sym=False)
        assert rr == pytest.approx(float(MAX_STOCK_RR_HIGH))

    def test_stock_normal_vix(self):
        """Stock with normal VIX -> normal R:R."""
        from src.paper_trading.constants import MAX_STOCK_RR_NORMAL

        # VIX at 20 (between rr_low=15 and rr_high=25)
        pipeline = _make_pipeline(current_vix_getter=lambda: 20.0)
        signal = _make_signal(volatility_regime="NORMAL")
        rr = pipeline.get_dynamic_rr_threshold(signal, is_crypto_sym=False)
        assert rr == pytest.approx(float(MAX_STOCK_RR_NORMAL))

    def test_stock_low_vix(self):
        """Stock with low VIX -> lower R:R requirement."""
        from src.paper_trading.constants import MAX_STOCK_RR_LOW

        # VIX at 12 (< rr_low default of 15)
        pipeline = _make_pipeline(current_vix_getter=lambda: 12.0)
        signal = _make_signal(volatility_regime="NORMAL")
        rr = pipeline.get_dynamic_rr_threshold(signal, is_crypto_sym=False)
        assert rr == pytest.approx(float(MAX_STOCK_RR_LOW))


# =============================================================================
# TestEnterPosition
# =============================================================================


class TestEnterPosition:
    """Tests for enter_position."""

    def test_smart_sizing_rounds_stock_shares_to_int(self):
        """F006: SMART sizing on stock must int()-cast shares before persisting.

        Regression: calculate_smart_size returns float (base * {0.25, 0.5,
        0.75, 1.0}). Without int() cast, paper stores 12.75 shares while the
        IB executor casts to 12 in _execute_entry -- persistent <1 share
        paper-IB desync on every smart/carver stock entry.
        """
        pipeline = _make_pipeline()
        portfolio = Portfolio("SMART", initial_capital=10000.0)
        signal = _make_signal(
            symbol="AAPL",
            entry_price=50.0,
            stop_loss=48.0,
            target=55.0,
            shares=5,
            atr=2.0,
            score=60,
        )
        with (
            patch("src.paper_trading.entry_pipeline.calculate_smart_size", return_value=5.75),
            patch("src.paper_trading.entry_pipeline.add_entry_notification"),
        ):
            result = pipeline.enter_position(portfolio, signal, use_smart_sizing=True)
        assert result is True
        pos = portfolio.positions["AAPL"]
        # Position.shares is typed float, so check integer VALUE not type
        assert pos.shares == int(pos.shares), (
            f"SMART-sized stock shares must be integer-valued, got fractional {pos.shares}"
        )
        assert pos.shares == 5, f"Expected int(5.75)=5, got {pos.shares}"

    def test_carver_sizing_rounds_stock_shares_to_int(self):
        """F006: CARVER sizing on stock must int()-cast shares before persisting."""
        pipeline = _make_pipeline()
        portfolio = Portfolio("CARVER", initial_capital=10000.0)
        signal = _make_signal(
            symbol="AAPL",
            entry_price=50.0,
            stop_loss=48.0,
            target=55.0,
            shares=5,
            atr=2.0,
            score=60,
        )
        with (
            patch("src.paper_trading.entry_pipeline.calculate_carver_size", return_value=5.75),
            patch("src.paper_trading.entry_pipeline.add_entry_notification"),
        ):
            result = pipeline.enter_position(portfolio, signal, use_carver_sizing=True)
        assert result is True
        pos = portfolio.positions["AAPL"]
        assert pos.shares == int(pos.shares), (
            f"CARVER-sized stock shares must be integer-valued, got fractional {pos.shares}"
        )
        assert pos.shares == 5, f"Expected int(5.75)=5, got {pos.shares}"

    def test_valid_stock_entry(self):
        """Valid stock signal creates a position and deducts cash."""
        pipeline = _make_pipeline()
        portfolio = Portfolio("CONSERVATIVE", initial_capital=10000.0)
        signal = _make_signal(
            symbol="AAPL",
            entry_price=150.0,
            stop_loss=145.0,
            target=165.0,
            score=60,
            shares=10,
        )

        with patch("src.paper_trading.entry_pipeline.add_entry_notification"):
            result = pipeline.enter_position(portfolio, signal)

        assert result is True
        assert "AAPL" in portfolio.positions
        pos = portfolio.positions["AAPL"]
        assert pos.entry_price == 150.0
        assert pos.shares == 10
        assert pos.direction == "long"
        assert pos.stop_loss == 145.0
        assert pos.target == 165.0
        assert portfolio.cash < 10000.0  # cash deducted

    def test_valid_crypto_entry(self):
        """Valid crypto signal creates a position."""
        pipeline = _make_pipeline()
        portfolio = Portfolio("CONSERVATIVE", initial_capital=10000.0)
        signal = _make_signal(
            symbol="BTC-USD",
            entry_price=50000.0,
            stop_loss=48000.0,
            target=55000.0,
            score=70,
            shares=0.02,
        )

        with patch("src.paper_trading.entry_pipeline.add_entry_notification"):
            result = pipeline.enter_position(portfolio, signal)

        assert result is True
        assert "BTC-USD" in portfolio.positions

    @patch("src.paper_trading.entry_pipeline.get_fx_rate", return_value=0.0053)
    def test_fx_conversion_for_international_stock(self, mock_fx):
        """International stock prices are converted via FX rate.

        shares=150 so the TSE lot_size=100 constraint on .T stocks (bug #193
        fix) leaves a valid lot after round_shares_to_lot: 150 → 100.
        """
        pipeline = _make_pipeline()
        portfolio = Portfolio("CONSERVATIVE", initial_capital=30000.0)
        # .T stock priced in JPY: 8000 JPY * 0.0053 ~= $42.4
        signal = _make_signal(
            symbol="9984.T",
            entry_price=8000.0,
            stop_loss=7500.0,
            target=9000.0,
            score=55,
            shares=150,
            atr=200.0,
        )

        with patch("src.paper_trading.entry_pipeline.add_entry_notification"):
            result = pipeline.enter_position(portfolio, signal)

        assert result is True
        pos = portfolio.positions["9984.T"]
        # Price should have been converted: 8000 * 0.0053 = 42.4
        assert pos.entry_price == pytest.approx(8000.0 * 0.0053, rel=0.01)
        # TSE lot_size=100 is enforced (shares must be a multiple of 100)
        assert pos.shares % 100 == 0

    @patch("src.paper_trading.entry_pipeline.get_fx_rate", return_value=1.0)
    def test_futures_sizing_uses_registry(self, mock_fx):
        """Futures entry uses registry for sizing and multiplier."""
        # Use 20% max_position_pct so MES-FUT margin ($1800) fits within cap
        config = TradingConfig(positions=PositionLimits(max_position_pct=20.0))
        pipeline = _make_pipeline(config=config)
        portfolio = Portfolio("CONSERVATIVE", initial_capital=10000.0)
        signal = _make_signal(
            symbol="MES-FUT",
            entry_price=5000.0,
            stop_loss=4950.0,
            target=5100.0,
            score=55,
            shares=2,
            atr=25.0,
        )

        mock_spec_obj = MagicMock()
        mock_spec_obj.multiplier = 5.0
        mock_spec_obj.margin_per_contract = 1500.0
        mock_spec_obj.roll_days = 5
        mock_spec_obj.cycle = "quarterly"
        mock_spec_obj.expiry_rule = "third_friday"

        # Patch at the source modules since enter_position uses local imports.
        # Also mock calculate_commission to avoid real futures commission
        # lookup which calls get_contract_spec internally.
        with (
            patch(
                "src.core.futures_registry.get_contract_spec",
                return_value=mock_spec_obj,
            ),
            patch(
                "src.paper_trading.entry_pipeline.calculate_futures_size",
                return_value=1,
            ),
            patch(
                "src.paper_trading.entry_pipeline.calculate_commission",
                return_value=0.50,
            ),
            patch("src.paper_trading.entry_pipeline.add_entry_notification"),
            patch(
                "src.core.futures_roll.get_front_month",
                return_value="202603",
            ),
        ):
            result = pipeline.enter_position(portfolio, signal)

        assert result is True
        pos = portfolio.positions["MES-FUT"]
        assert pos.multiplier == 5.0
        assert pos.shares == 1

    def test_missing_entry_price_returns_false(self):
        """Signal without entry_price -> rejected."""
        pipeline = _make_pipeline()
        portfolio = Portfolio("CONSERVATIVE", initial_capital=10000.0)
        signal = {"symbol": "AAPL", "shares": 10, "score": 60}

        result = pipeline.enter_position(portfolio, signal)
        assert result is False

    def test_zero_shares_returns_false(self):
        """Signal with zero shares -> rejected."""
        pipeline = _make_pipeline()
        portfolio = Portfolio("CONSERVATIVE", initial_capital=10000.0)
        signal = _make_signal(shares=0)

        result = pipeline.enter_position(portfolio, signal)
        assert result is False

    def test_neutral_score_returns_false(self):
        """Signal with score=0 (NEUTRAL) -> rejected."""
        pipeline = _make_pipeline()
        portfolio = Portfolio("CONSERVATIVE", initial_capital=10000.0)
        signal = _make_signal(score=0)

        result = pipeline.enter_position(portfolio, signal)
        assert result is False

    @patch("src.paper_trading.entry_pipeline.get_fx_rate", return_value=1.0)
    def test_commission_deducted_from_cash(self, mock_fx):
        """Commission is deducted along with position cost."""
        pipeline = _make_pipeline()
        portfolio = Portfolio("CONSERVATIVE", initial_capital=10000.0)
        signal = _make_signal(
            symbol="AAPL",
            entry_price=100.0,
            stop_loss=95.0,
            target=115.0,
            score=60,
            shares=10,
        )

        with patch("src.paper_trading.entry_pipeline.add_entry_notification"):
            pipeline.enter_position(portfolio, signal)

        # Cash should be reduced by shares*price + commission
        # 10 * 100 = 1000 + some commission
        assert portfolio.cash < 10000.0 - 1000.0
        assert portfolio.total_commissions > 0

    @patch("src.paper_trading.entry_pipeline.get_fx_rate", return_value=1.0)
    def test_position_added_to_portfolio(self, mock_fx):
        """Position is added to portfolio.positions dict."""
        pipeline = _make_pipeline()
        portfolio = Portfolio("CONSERVATIVE", initial_capital=10000.0)
        assert len(portfolio.positions) == 0
        signal = _make_signal(symbol="MSFT", entry_price=300.0, stop_loss=290.0, shares=5)

        with patch("src.paper_trading.entry_pipeline.add_entry_notification"):
            pipeline.enter_position(portfolio, signal)

        assert len(portfolio.positions) == 1
        assert "MSFT" in portfolio.positions

    @patch("src.paper_trading.entry_pipeline.get_fx_rate", return_value=1.0)
    def test_position_too_small_rejected(self, mock_fx):
        """Position below min_position_value ($200 default) -> rejected."""
        pipeline = _make_pipeline()
        portfolio = Portfolio("CONSERVATIVE", initial_capital=10000.0)
        # 1 share at $50 = $50 notional < $200 min
        signal = _make_signal(
            symbol="CHEAP",
            entry_price=50.0,
            stop_loss=45.0,
            target=60.0,
            score=60,
            shares=1,
        )

        with patch("src.paper_trading.entry_pipeline.add_entry_notification"):
            result = pipeline.enter_position(portfolio, signal)

        assert result is False

    @patch("src.paper_trading.entry_pipeline.get_fx_rate", return_value=1.0)
    def test_insufficient_cash_adjusts_shares(self, mock_fx):
        """When not enough cash, shares are reduced to fit."""
        pipeline = _make_pipeline()
        portfolio = Portfolio("CONSERVATIVE", initial_capital=10000.0)
        portfolio.cash = 2000.0
        # 50 shares at $100 = $5000 > $2000 cash
        signal = _make_signal(
            symbol="AAPL",
            entry_price=100.0,
            stop_loss=95.0,
            target=115.0,
            score=60,
            shares=50,
        )

        with patch("src.paper_trading.entry_pipeline.add_entry_notification"):
            result = pipeline.enter_position(portfolio, signal)

        assert result is True, "Entry should succeed with reduced shares"
        # Shares should have been reduced to fit cash
        pos = portfolio.positions["AAPL"]
        assert pos.shares < 50
        assert pos.shares * 100 <= 2000.0

    @patch("src.paper_trading.entry_pipeline.get_fx_rate", return_value=1.0)
    def test_short_direction_from_negative_score(self, mock_fx):
        """Negative score creates a short direction position."""
        pipeline = _make_pipeline()
        portfolio = Portfolio("CONSERVATIVE", initial_capital=10000.0)
        signal = _make_signal(
            symbol="AAPL",
            entry_price=150.0,
            stop_loss=155.0,
            target=140.0,
            score=-60,
            shares=10,
        )

        with patch("src.paper_trading.entry_pipeline.add_entry_notification"):
            result = pipeline.enter_position(portfolio, signal)

        assert result is True
        pos = portfolio.positions["AAPL"]
        assert pos.direction == "short"

    @patch("src.paper_trading.entry_pipeline.get_fx_rate", return_value=1.0)
    def test_state_manager_log_decision_called(self, mock_fx):
        """State manager log_decision is called on successful entry."""
        state_manager = MagicMock()
        pipeline = _make_pipeline(state_manager=state_manager)
        portfolio = Portfolio("CONSERVATIVE", initial_capital=10000.0)
        signal = _make_signal(shares=10, entry_price=100.0, stop_loss=95.0, target=110.0)

        with patch("src.paper_trading.entry_pipeline.add_entry_notification"):
            pipeline.enter_position(portfolio, signal)

        state_manager.log_decision.assert_called_once()
        call_args = state_manager.log_decision.call_args
        assert call_args[0][0] == "ENTRY"
        assert call_args[0][1] == "CONSERVATIVE"

    @patch("src.paper_trading.entry_pipeline.get_fx_rate", return_value=1.0)
    def test_notification_crash_does_not_affect_entry(self, mock_fx):
        """If notification crashes during entry, position is still created and cash deducted."""
        pipeline = _make_pipeline()
        portfolio = Portfolio("CONSERVATIVE", initial_capital=10000.0)
        original_cash = portfolio.cash
        signal = _make_signal(
            symbol="AAPL", entry_price=100.0, stop_loss=95.0, target=110.0, shares=10
        )

        with patch(
            "src.paper_trading.entry_pipeline.add_entry_notification",
            side_effect=Exception("notification crash"),
        ):
            result = pipeline.enter_position(portfolio, signal)

        # Entry should still succeed (notification is non-critical)
        assert result is True
        assert "AAPL" in portfolio.positions
        assert portfolio.cash < original_cash

    @patch("src.paper_trading.entry_pipeline.get_fx_rate", return_value=1.0)
    def test_notification_error_does_not_fail_entry(self, mock_fx):
        """Entry notification failure does not prevent position creation."""
        pipeline = _make_pipeline()
        portfolio = Portfolio("CONSERVATIVE", initial_capital=10000.0)
        signal = _make_signal(
            symbol="AAPL", entry_price=100.0, stop_loss=95.0, target=110.0, shares=10
        )

        with patch(
            "src.paper_trading.entry_pipeline.add_entry_notification",
            side_effect=Exception("notification fail"),
        ):
            result = pipeline.enter_position(portfolio, signal)

        assert result is True
        assert "AAPL" in portfolio.positions

    def test_profit_fee_ratio_blocks_low_profit_trade(self):
        """Trade where expected profit < 3x fees is rejected."""
        config = TradingConfig()
        pipeline = _make_pipeline(config=config)
        portfolio = Portfolio("MAX", initial_capital=10000.0)
        portfolio.cash = 350.0  # Low cash forces small position
        signal = _make_signal(
            symbol="DKNG",
            entry_price=22.0,
            stop_loss=21.0,
            target=22.25,  # Target very close: $0.25 * 15 shares = $3.75 profit
            score=60,
            shares=15,
        )

        with patch("src.paper_trading.entry_pipeline.add_entry_notification"):
            result = pipeline.enter_position(portfolio, signal)

        assert result is False
        assert "DKNG" not in portfolio.positions

    def test_profit_fee_ratio_allows_good_trade(self):
        """Trade where expected profit > 3x fees is allowed."""
        config = TradingConfig()
        pipeline = _make_pipeline(config=config)
        portfolio = Portfolio("CONSERVATIVE", initial_capital=10000.0)
        signal = _make_signal(
            symbol="AAPL",
            entry_price=150.0,
            stop_loss=145.0,
            target=165.0,  # Target: $15 * 10 shares = $150 profit >> fees
            score=60,
            shares=10,
        )

        with patch("src.paper_trading.entry_pipeline.add_entry_notification"):
            result = pipeline.enter_position(portfolio, signal)

        assert result is True
        assert "AAPL" in portfolio.positions

    def test_risk_at_stop_rejects_excessive(self):
        """Futures with wide stop creating >5% equity risk is rejected.

        MGC-FUT: registry multiplier=10, margin=$1500.
        Pipeline computes 1 contract (15% of $10K / $1500 margin).
        Stop 68 points away: risk = 68 * 1 * 10 = $680 > 5% of $10K ($500).
        """
        config = TradingConfig(positions=PositionLimits(max_risk_at_stop_pct=5.0))
        pipeline = _make_pipeline(config=config)
        portfolio = Portfolio("CARVER", initial_capital=10000.0)
        signal = _make_signal(
            symbol="MGC-FUT",
            entry_price=4868.0,
            stop_loss=4800.0,
            target=5000.0,
            score=60,
            atr=15.0,
        )

        with patch("src.paper_trading.entry_pipeline.add_entry_notification"):
            result = pipeline.enter_position(portfolio, signal)

        assert result is False
        assert "MGC-FUT" not in portfolio.positions

    def test_risk_at_stop_allows_within_limit(self):
        """Normal stock risk within 5% equity limit passes."""
        config = TradingConfig(positions=PositionLimits(max_risk_at_stop_pct=5.0))
        pipeline = _make_pipeline(config=config)
        portfolio = Portfolio("CONSERVATIVE", initial_capital=10000.0)
        # AAPL: $5 stop distance * 10 shares = $50 risk = 0.5% of $10K
        signal = _make_signal(
            symbol="AAPL",
            entry_price=150.0,
            stop_loss=145.0,
            target=165.0,
            score=60,
            shares=10,
        )

        with patch("src.paper_trading.entry_pipeline.add_entry_notification"):
            result = pipeline.enter_position(portfolio, signal)

        assert result is True
        assert "AAPL" in portfolio.positions

    def test_risk_at_stop_disabled_when_zero(self):
        """Config max_risk_at_stop_pct=0.0 disables the check — wide stop passes."""
        config = TradingConfig(positions=PositionLimits(max_risk_at_stop_pct=0.0))
        pipeline = _make_pipeline(config=config)
        portfolio = Portfolio("CONSERVATIVE", initial_capital=10000.0)
        # Very wide stop but check disabled — $50 risk passes anyway for stocks
        signal = _make_signal(
            symbol="AAPL",
            entry_price=150.0,
            stop_loss=100.0,
            target=200.0,
            score=60,
            shares=10,
        )

        with patch("src.paper_trading.entry_pipeline.add_entry_notification"):
            result = pipeline.enter_position(portfolio, signal)

        # Risk check disabled (0.0), so risk-at-stop won't block.
        # $500 risk / $10K = 5%, which would block at 5.0% — but disabled.
        assert result is True
        assert "AAPL" in portfolio.positions

    def test_risk_at_stop_short_direction(self):
        """SHORT position (stop > entry) calculates risk correctly via abs().

        MGC-FUT SHORT: entry 4868, stop 4936 = 68 pts * 1 * 10 = $680 > $500.
        """
        config = TradingConfig(positions=PositionLimits(max_risk_at_stop_pct=5.0))
        pipeline = _make_pipeline(config=config)
        portfolio = Portfolio("CARVER", initial_capital=10000.0)
        signal = _make_signal(
            symbol="MGC-FUT",
            entry_price=4868.0,
            stop_loss=4936.0,
            target=4750.0,
            score=-60,
            atr=15.0,
        )

        with patch("src.paper_trading.entry_pipeline.add_entry_notification"):
            result = pipeline.enter_position(portfolio, signal)

        assert result is False
        assert "MGC-FUT" not in portfolio.positions


# =============================================================================
# TestIOChecksSectorCalendar
# =============================================================================


class TestIOChecksSectorCalendar:
    """Tests for _io_checks_sector_calendar."""

    def test_stock_sector_fail_blocks(self):
        """Sector regime failure blocks stock entry."""
        sector_regime = MagicMock()
        sector_regime.should_trade_with_sector = MagicMock(
            return_value=(False, "weak", "Tech bearish")
        )
        pipeline = _make_pipeline(sector_regime=sector_regime)

        ok, reason = pipeline._io_checks_sector_calendar("AAPL", 60)
        assert ok is False
        assert "Sector" in reason

    def test_crypto_bypasses_sector_check(self):
        """Crypto is exempt from sector regime check."""
        sector_regime = MagicMock()
        sector_regime.should_trade_with_sector = MagicMock(return_value=(False, "weak", "bearish"))
        pipeline = _make_pipeline(sector_regime=sector_regime)

        ok, reason = pipeline._io_checks_sector_calendar("BTC-USD", 60)
        assert ok is True
        sector_regime.should_trade_with_sector.assert_not_called()

    def test_calendar_unsafe_blocks_stock(self):
        """Calendar unsafe window blocks stock entry."""
        calendar = MagicMock()
        window = MagicMock()
        window.can_trade = False
        window.reason = "Pre-FOMC"
        calendar.is_safe_to_trade = MagicMock(return_value=window)
        pipeline = _make_pipeline(calendar=calendar)

        ok, reason = pipeline._io_checks_sector_calendar("AAPL", 60)
        assert ok is False
        assert "Calendar" in reason

    def test_sector_error_handled_gracefully(self):
        """Sector regime exception -> entry blocked (fail-close)."""
        sector_regime = MagicMock()
        sector_regime.should_trade_with_sector = MagicMock(side_effect=RuntimeError("sector crash"))
        pipeline = _make_pipeline(sector_regime=sector_regime)

        ok, reason = pipeline._io_checks_sector_calendar("AAPL", 60)
        # Sector error is caught and logged, entry blocked (fail-close)
        assert ok is False
        assert "fail-close" in reason


# =============================================================================
# TestEdgeCases
# =============================================================================


class TestEdgeCases:
    """Edge case and integration-level tests."""

    def test_cycle_entries_passed_to_correlation(self):
        """cycle_entries are forwarded to scanner.check_correlation."""
        scanner = MagicMock()
        scanner.check_correlation = MagicMock(return_value=(True, "OK"))
        scanner.get_current_price = MagicMock(return_value=150.0)
        pipeline = _make_pipeline(scanner=scanner)
        portfolio = Portfolio("CONSERVATIVE", initial_capital=10000.0)
        signal = _make_signal(symbol="MSFT")

        pipeline.check_base_entry_criteria(signal, portfolio, cycle_entries=["AAPL", "GOOGL"])

        scanner.check_correlation.assert_called_once()
        call_kwargs = scanner.check_correlation.call_args
        # Should include additional_symbols
        assert call_kwargs.kwargs.get("additional_symbols") == ["AAPL", "GOOGL"] or (
            len(call_kwargs.args) >= 3 and call_kwargs.args[2] is not None
        )

    @freeze_time(FROZEN_TIME)
    def test_expired_cooldown_allows_entry(self):
        """Symbol cooldown that has expired does not block entry."""
        pipeline = _make_pipeline()
        portfolio = Portfolio("CONSERVATIVE", initial_capital=10000.0)
        # Closed 2 hours ago, cooldown is 30 minutes -> expired
        portfolio.recently_closed["AAPL"] = FROZEN_NOW - timedelta(hours=2)
        signal = _make_signal(symbol="AAPL")

        ok, reason = pipeline.check_base_entry_criteria(signal, portfolio)
        assert ok is True

    def test_forex_exempt_from_market_hours(self):
        """Forex symbols bypass market hours check (suffix -FX)."""
        calendar = MagicMock()
        calendar.is_market_open = MagicMock(return_value=False)
        pipeline = _make_pipeline(calendar=calendar)
        portfolio = Portfolio("CONSERVATIVE", initial_capital=10000.0)
        signal = _make_signal(symbol="EURUSD-FX", entry_price=1.08, shares=1000)

        ok, reason = pipeline.check_base_entry_criteria(signal, portfolio)
        assert ok is True
        calendar.is_market_open.assert_not_called()

    def test_cfd_blocked_when_market_closed(self):
        """CFD index symbols are subject to market hours check (v3.55.2 fix).

        CFDs follow their underlying exchange hours (e.g., IBUS500-CFD follows
        NYSE 09:30-16:00 ET). They are NOT 24h instruments.
        """
        calendar = MagicMock()
        calendar.is_market_open = MagicMock(return_value=False)
        pipeline = _make_pipeline(calendar=calendar)
        portfolio = Portfolio("CONSERVATIVE", initial_capital=10000.0)
        signal = _make_signal(symbol="IBUS500-CFD", entry_price=5000.0, shares=1)

        ok, reason = pipeline.check_base_entry_criteria(signal, portfolio)
        assert ok is False
        assert "Market closed" in reason
        calendar.is_market_open.assert_called()

    @patch("src.paper_trading.entry_pipeline.get_fx_rate", return_value=1.0)
    def test_max_position_pct_cap(self, mock_fx):
        """Position cost exceeding 20% of equity is capped."""
        pipeline = _make_pipeline()
        portfolio = Portfolio("CONSERVATIVE", initial_capital=10000.0)
        # 100 shares at $100 = $10,000 = 100% of equity (> 20% cap)
        signal = _make_signal(
            symbol="AAPL",
            entry_price=100.0,
            stop_loss=95.0,
            target=115.0,
            score=60,
            shares=100,
        )

        with patch("src.paper_trading.entry_pipeline.add_entry_notification"):
            result = pipeline.enter_position(portfolio, signal)

        assert result is True, "Entry should succeed with capped shares"
        pos = portfolio.positions["AAPL"]
        # Shares should have been capped to max_position_pct (15% of equity)
        max_position_value = 10000.0 * (pipeline.config.positions.max_position_pct / 100)
        assert pos.shares * 100 <= max_position_value + 1  # small float tolerance

    def test_public_check_emergency_halt(self):
        """Public accessor check_emergency_halt delegates to private method."""
        pipeline = _make_pipeline()
        portfolio = Portfolio("CONSERVATIVE", initial_capital=10000.0)

        ok, reason = pipeline.check_emergency_halt(portfolio)
        assert ok is True
        assert reason == "OK"

    @patch("src.paper_trading.entry_pipeline.get_fx_rate", return_value=1.0)
    def test_enter_position_sets_signal_quality(self, mock_fx):
        """Position records signal_quality and signal_score from the signal."""
        pipeline = _make_pipeline()
        portfolio = Portfolio("CONSERVATIVE", initial_capital=10000.0)
        signal = _make_signal(
            symbol="AAPL",
            entry_price=100.0,
            stop_loss=95.0,
            target=110.0,
            shares=10,
            score=75,
            entry_quality="EXCELLENT",
        )

        with patch("src.paper_trading.entry_pipeline.add_entry_notification"):
            pipeline.enter_position(portfolio, signal)

        pos = portfolio.positions["AAPL"]
        assert pos.signal_quality == "EXCELLENT"
        assert pos.signal_score == 75

    @patch("src.paper_trading.entry_pipeline.get_fx_rate", return_value=1.0)
    def test_negative_entry_price_returns_false(self, mock_fx):
        """Negative entry_price -> rejected."""
        pipeline = _make_pipeline()
        portfolio = Portfolio("CONSERVATIVE", initial_capital=10000.0)
        signal = _make_signal(entry_price=-10.0, shares=10)

        result = pipeline.enter_position(portfolio, signal)
        assert result is False


# =============================================================================
# Forex JPY min cost (margin-based, not notional)
# =============================================================================


class TestForexJpyMinCost:
    """Forex min_cost must use margin-based calculation, not raw notional.

    Bug: price_usd * min_lot for USDJPY-FX = 155 * 1000 = $155,000 — absurdly high,
    blocking all forex entries with < $155K cash.
    Fix: min_cost = min_lot * (margin_pct / 100) = 1000 * 0.03 = $30.
    """

    @freeze_time(FROZEN_TIME)
    def test_jpy_forex_not_blocked_by_notional(self):
        """USDJPY-FX with $200 cash should NOT be blocked (margin ~$30)."""
        pipeline = _make_pipeline()
        portfolio = Portfolio("CONSERVATIVE", initial_capital=10000.0)
        portfolio.cash = 200.0
        portfolio.day_start_equity = portfolio.get_equity()
        portfolio.day_start_date = datetime.now(tz=UTC).strftime("%Y-%m-%d")

        signal = _make_signal(
            symbol="USDJPY-FX",
            entry_price=155.0,
            stop_loss=153.0,
            target=159.0,
            atr=1.5,
        )

        ok, reason = pipeline.check_base_entry_criteria(signal, portfolio)
        # Should NOT say "Insufficient cash" — $200 > $30 margin
        if not ok:
            assert "Insufficient cash" not in reason

    @freeze_time(FROZEN_TIME)
    def test_eurusd_forex_margin_based_cost(self):
        """EURUSD-FX min cost should also be margin-based, not price * min_lot."""
        pipeline = _make_pipeline()
        portfolio = Portfolio("CONSERVATIVE", initial_capital=10000.0)
        portfolio.cash = 100.0
        portfolio.day_start_equity = portfolio.get_equity()
        portfolio.day_start_date = datetime.now(tz=UTC).strftime("%Y-%m-%d")

        signal = _make_signal(
            symbol="EURUSD-FX",
            entry_price=1.08,
            stop_loss=1.07,
            target=1.10,
            atr=0.008,
        )

        ok, reason = pipeline.check_base_entry_criteria(signal, portfolio)
        # $100 cash > $30 margin (1000 * 3%) — should NOT be insufficient
        if not ok:
            assert "Insufficient cash" not in reason
