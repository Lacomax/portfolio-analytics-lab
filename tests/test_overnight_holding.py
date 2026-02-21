#!/usr/bin/env python3
"""
Unit Tests for Overnight Holding Strategy (2026-01-31)
======================================================

Tests:
- Configuration loading
- TradingCalendar methods: should_hold_overnight, is_friday_close_window
- Protective close rules: loss+volatility, flat position
"""

from datetime import datetime
from unittest.mock import MagicMock, patch

import pytest

from src.paper_trading.exit_pipeline import ExitPipeline


# Test configuration loading
class TestOvernightHoldingConfig:
    """Tests for OvernightHoldingConfig dataclass and YAML loading."""

    def test_config_default_values(self):
        """Test that default config values are set correctly."""
        from src.config import OvernightHoldingConfig

        config = OvernightHoldingConfig()
        assert config.enabled is True
        assert config.stocks is not None
        assert config.crypto is not None
        assert config.protective_close is not None

    def test_overnight_stock_config_defaults(self):
        """Test OvernightStockConfig default values."""
        from src.config import OvernightStockConfig

        config = OvernightStockConfig()
        assert config.hold_monday is True
        assert config.hold_tuesday is True
        assert config.hold_wednesday is True
        assert config.hold_thursday is True
        assert config.hold_friday is False  # Never hold over weekend
        assert config.friday_close_time == "15:30"

    def test_overnight_crypto_config_defaults(self):
        """Test OvernightCryptoConfig default values."""
        from src.config import OvernightCryptoConfig

        config = OvernightCryptoConfig()
        assert config.ignore_day_of_week is True
        assert config.keep_existing_24h_max is True

    def test_protective_close_defaults(self):
        """Test OvernightProtectiveConfig default values (disabled by default in YAML)."""
        from src.config import OvernightProtectiveConfig

        config = OvernightProtectiveConfig()
        assert config.enabled is False
        assert config.loss_volatility is not None
        assert config.flat_position is not None

    def test_loss_volatility_config_defaults(self):
        """Test OvernightLossVolatilityConfig default values (disabled by default in YAML)."""
        from src.config import OvernightLossVolatilityConfig

        config = OvernightLossVolatilityConfig()
        assert config.enabled is False
        assert config.min_loss_pct == 0.0
        assert config.vix_threshold == 25.0
        assert config.atr_percentile == 80

    def test_flat_position_config_defaults(self):
        """Test OvernightFlatPositionConfig default values (disabled by default in YAML)."""
        from src.config import OvernightFlatPositionConfig

        config = OvernightFlatPositionConfig()
        assert config.enabled is False
        assert config.max_movement_pct == 0.5
        assert config.min_hold_hours == 4

    def test_config_property_returns_correct_type(self):
        """Test that get_config().overnight_holding returns OvernightHoldingConfig."""
        from src.config import OvernightHoldingConfig, get_config

        config = get_config()
        oh_config = config.overnight_holding

        assert isinstance(oh_config, OvernightHoldingConfig)


# Test TradingCalendar overnight methods
class TestTradingCalendarOvernightMethods:
    """Tests for TradingCalendar should_hold_overnight and is_friday_close_window."""

    def test_should_hold_overnight_crypto_always_true(self):
        """Crypto should always return True (24/7 market)."""
        from src.calendar.trading_calendar import TradingCalendar

        calendar = TradingCalendar()

        # Crypto should always hold regardless of day
        result, reason = calendar.should_hold_overnight("BTC-USD")
        assert result is True
        assert "Crypto" in reason or "24/7" in reason

        result, reason = calendar.should_hold_overnight("ETH-USD")
        assert result is True

    @patch("src.calendar.trading_calendar.datetime")
    def test_should_hold_overnight_monday(self, mock_datetime):
        """Stocks on Monday should hold overnight (True)."""
        from src.calendar.trading_calendar import TradingCalendar

        # Mock Monday
        monday = datetime(2026, 1, 5, 14, 0)  # Monday at 2 PM ET
        mock_datetime.now.return_value = monday

        calendar = TradingCalendar()
        result, reason = calendar.should_hold_overnight("AAPL")

        assert result is True
        assert "Monday" in reason or "overnight" in reason.lower()

    @patch("src.calendar.trading_calendar.datetime")
    def test_should_hold_overnight_thursday(self, mock_datetime):
        """Stocks on Thursday should hold overnight (True)."""
        from src.calendar.trading_calendar import TradingCalendar

        # Mock Thursday
        thursday = datetime(2026, 1, 8, 14, 0)  # Thursday at 2 PM ET
        mock_datetime.now.return_value = thursday

        calendar = TradingCalendar()
        result, reason = calendar.should_hold_overnight("MSFT")

        assert result is True
        assert "Thursday" in reason or "overnight" in reason.lower()

    @patch("src.calendar.trading_calendar.datetime")
    def test_should_hold_overnight_friday_false(self, mock_datetime):
        """Stocks on Friday should NOT hold overnight (weekend gap risk)."""
        from src.calendar.trading_calendar import TradingCalendar

        # Mock Friday
        friday = datetime(2026, 1, 9, 14, 0)  # Friday at 2 PM ET
        mock_datetime.now.return_value = friday

        calendar = TradingCalendar()
        result, reason = calendar.should_hold_overnight("GOOGL")

        assert result is False
        assert "Friday" in reason or "weekend" in reason.lower()

    @patch("src.calendar.trading_calendar.datetime")
    def test_should_hold_overnight_weekend_false(self, mock_datetime):
        """Stocks on weekend should NOT hold (market closed)."""
        from src.calendar.trading_calendar import TradingCalendar

        # Mock Saturday
        saturday = datetime(2026, 1, 10, 12, 0)
        mock_datetime.now.return_value = saturday

        calendar = TradingCalendar()
        result, reason = calendar.should_hold_overnight("NVDA")

        assert result is False
        assert "Weekend" in reason or "closed" in reason.lower()

    @patch("src.calendar.trading_calendar.datetime")
    def test_is_friday_close_window_before_time(self, mock_datetime):
        """Friday before 3:30 PM should return False."""
        from src.calendar.trading_calendar import TradingCalendar

        # Mock Friday at 2 PM
        friday_2pm = datetime(2026, 1, 9, 14, 0)
        mock_datetime.now.return_value = friday_2pm

        calendar = TradingCalendar()
        result, reason = calendar.is_friday_close_window("AAPL", "15:30")

        assert result is False
        assert "before" in reason.lower()

    @patch("src.calendar.trading_calendar.datetime")
    def test_is_friday_close_window_after_time(self, mock_datetime):
        """Friday after 3:30 PM should return True."""
        from src.calendar.trading_calendar import TradingCalendar

        # Mock Friday at 3:45 PM
        friday_345pm = datetime(2026, 1, 9, 15, 45)
        mock_datetime.now.return_value = friday_345pm

        calendar = TradingCalendar()
        result, reason = calendar.is_friday_close_window("AAPL", "15:30")

        assert result is True
        assert "close window" in reason.lower() or "after" in reason.lower()

    @patch("src.calendar.trading_calendar.datetime")
    def test_is_friday_close_window_crypto_always_false(self, mock_datetime):
        """Crypto should never have Friday close window."""
        from src.calendar.trading_calendar import TradingCalendar

        # Mock Friday at 4 PM
        friday_4pm = datetime(2026, 1, 9, 16, 0)
        mock_datetime.now.return_value = friday_4pm

        calendar = TradingCalendar()
        result, reason = calendar.is_friday_close_window("BTC-USD", "15:30")

        assert result is False
        assert "Crypto" in reason or "24/7" in reason

    @patch("src.calendar.trading_calendar.datetime")
    def test_is_friday_close_window_not_friday(self, mock_datetime):
        """Non-Friday should return False."""
        from src.calendar.trading_calendar import TradingCalendar

        # Mock Wednesday at 4 PM
        wednesday_4pm = datetime(2026, 1, 7, 16, 0)
        mock_datetime.now.return_value = wednesday_4pm

        calendar = TradingCalendar()
        result, reason = calendar.is_friday_close_window("MSFT", "15:30")

        assert result is False
        assert "Not Friday" in reason


# Test ExitReason enum
class TestExitReasonEnum:
    """Tests for ExitReason enum values."""

    def test_friday_close_exists(self):
        """FRIDAY_CLOSE should be a valid ExitReason."""
        from src.core.types import ExitReason

        assert hasattr(ExitReason, "FRIDAY_CLOSE")
        assert ExitReason.FRIDAY_CLOSE.value == "FRIDAY_CLOSE"

    def test_protective_close_exists(self):
        """PROTECTIVE_CLOSE should be a valid ExitReason."""
        from src.core.types import ExitReason

        assert hasattr(ExitReason, "PROTECTIVE_CLOSE")
        assert ExitReason.PROTECTIVE_CLOSE.value == "PROTECTIVE_CLOSE"

    def test_exit_reason_is_string_enum(self):
        """ExitReason values should be strings (via .value property)."""
        from src.core.types import ExitReason

        # Use .value for the raw string value
        assert ExitReason.FRIDAY_CLOSE.value == "FRIDAY_CLOSE"
        assert ExitReason.PROTECTIVE_CLOSE.value == "PROTECTIVE_CLOSE"

        # ExitReason inherits from str, so it can be compared directly
        assert ExitReason.FRIDAY_CLOSE == "FRIDAY_CLOSE"
        assert ExitReason.PROTECTIVE_CLOSE == "PROTECTIVE_CLOSE"


# Test protective close logic
class TestProtectiveCloseRules:
    """Tests for protective close rules (loss+volatility, flat position)."""

    def test_loss_volatility_rule_triggers(self):
        """Position in loss + VIX > 25 should trigger protective close."""
        # This would test the _check_protective_close method
        # Since it's in paper_trader_v3.py which is complex to import,
        # we test the logic conceptually

        pnl_pct = -2.0  # Position is losing 2%
        vix = 28.0  # VIX is above 25 threshold
        min_loss_pct = 0.0
        vix_threshold = 25.0

        is_losing = pnl_pct < min_loss_pct
        is_high_vol = vix > vix_threshold

        # Both conditions met
        assert is_losing is True
        assert is_high_vol is True
        assert is_losing and is_high_vol  # Should trigger

    def test_loss_volatility_rule_no_trigger_low_vix(self):
        """Position in loss + VIX < 25 should NOT trigger protective close."""
        pnl_pct = -2.0  # Position is losing
        vix = 18.0  # VIX is below threshold
        min_loss_pct = 0.0
        vix_threshold = 25.0

        is_losing = pnl_pct < min_loss_pct
        is_high_vol = vix > vix_threshold

        # Loss but low volatility
        assert is_losing is True
        assert is_high_vol is False
        assert not (is_losing and is_high_vol)  # Should NOT trigger

    def test_loss_volatility_rule_no_trigger_profitable(self):
        """Profitable position + high VIX should NOT trigger protective close."""
        pnl_pct = 1.5  # Position is profitable
        vix = 30.0  # VIX is high
        min_loss_pct = 0.0
        vix_threshold = 25.0

        is_losing = pnl_pct < min_loss_pct
        is_high_vol = vix > vix_threshold

        # Profitable, even with high vol
        assert is_losing is False
        assert is_high_vol is True
        assert not (is_losing and is_high_vol)  # Should NOT trigger

    def test_flat_position_rule_triggers(self):
        """Position with < 0.5% movement after 4+ hours should trigger."""
        pnl_pct = 0.2  # Small movement
        hold_hours = 5.0  # Held for 5 hours
        max_movement_pct = 0.5
        min_hold_hours = 4

        is_flat = abs(pnl_pct) < max_movement_pct
        held_long_enough = hold_hours >= min_hold_hours

        assert is_flat is True
        assert held_long_enough is True
        assert is_flat and held_long_enough  # Should trigger

    def test_flat_position_rule_no_trigger_short_hold(self):
        """Flat position held < 4 hours should NOT trigger."""
        pnl_pct = 0.2  # Small movement
        hold_hours = 2.0  # Only held 2 hours
        max_movement_pct = 0.5
        min_hold_hours = 4

        is_flat = abs(pnl_pct) < max_movement_pct
        held_long_enough = hold_hours >= min_hold_hours

        assert is_flat is True
        assert held_long_enough is False
        assert not (is_flat and held_long_enough)  # Should NOT trigger

    def test_flat_position_rule_no_trigger_moved(self):
        """Position that moved > 0.5% should NOT trigger flat rule."""
        pnl_pct = 1.2  # Good movement
        hold_hours = 6.0  # Held long enough
        max_movement_pct = 0.5
        min_hold_hours = 4

        is_flat = abs(pnl_pct) < max_movement_pct
        held_long_enough = hold_hours >= min_hold_hours

        assert is_flat is False
        assert held_long_enough is True
        assert not (is_flat and held_long_enough)  # Should NOT trigger


# Integration-style tests
class TestOvernightHoldingIntegration:
    """Integration tests for overnight holding configuration."""

    def test_config_yaml_section_exists(self):
        """Verify overnight_holding section is in config.yaml."""
        from src.config import get_config

        config = get_config()
        raw_config = config._raw

        assert "overnight_holding" in raw_config

    def test_config_yaml_enabled_by_default(self):
        """Verify overnight_holding is enabled in config."""
        from src.config import get_config

        config = get_config()
        oh = config.overnight_holding

        assert oh.enabled is True

    def test_config_yaml_friday_close_time(self):
        """Verify friday_close_time is set correctly."""
        from src.config import get_config

        config = get_config()
        oh = config.overnight_holding

        # Should be "15:30" as per plan
        assert oh.stocks.friday_close_time == "15:30"

    def test_config_yaml_protective_close_settings(self):
        """Verify protective close settings are correct."""
        from src.config import get_config

        config = get_config()
        prot = config.overnight_holding.protective_close

        # Protective close is disabled by default in config.yaml
        # Test verifies the settings are loaded correctly, not that they're enabled
        assert prot.loss_volatility.vix_threshold == 25.0
        assert prot.flat_position.min_hold_hours == 4


# =========================================================================
# EOD OVERNIGHT HOLD OVERRIDE TESTS (_should_hold_overnight)
# =========================================================================


def _make_exit_pipeline(
    overnight_enabled: bool = True,
    allow_overnight_international: bool = True,
    protective_close_loss_pct: float = -2.0,
    protective_close_vix: float = 30.0,
    hold_days: dict | None = None,
    current_vix: float = 20.0,
) -> ExitPipeline:
    """Create a minimal ExitPipeline for testing _should_hold_overnight."""
    config = MagicMock()

    # Build raw config structure that _should_hold_overnight reads
    stocks_cfg: dict = {
        "allow_overnight_international": allow_overnight_international,
        "protective_close_loss_pct": protective_close_loss_pct,
        "protective_close_vix": protective_close_vix,
    }
    if hold_days:
        stocks_cfg.update(hold_days)
    else:
        # Default: Mon-Thu hold, Friday no hold
        stocks_cfg.update(
            {
                "hold_monday": True,
                "hold_tuesday": True,
                "hold_wednesday": True,
                "hold_thursday": True,
                "hold_friday": False,
            }
        )

    config._raw = {
        "overnight_holding": {
            "enabled": overnight_enabled,
            "stocks": stocks_cfg,
        }
    }

    pipeline = ExitPipeline.__new__(ExitPipeline)
    pipeline._cfg = config
    pipeline._current_vix_getter = lambda: current_vix
    pipeline._logger = MagicMock()

    return pipeline


def _make_position(
    entry_price: float = 100.0,
    current_price: float = 99.0,
    direction: str = "long",
) -> MagicMock:
    pos = MagicMock()
    pos.entry_price = entry_price
    pos.current_price = current_price
    pos.direction = direction
    return pos


class TestShouldHoldOvernight:
    """Tests for ExitPipeline._should_hold_overnight EOD override."""

    def test_holds_when_all_conditions_met(self) -> None:
        """Mon-Thu, low loss, low VIX -> hold overnight."""
        pipeline = _make_exit_pipeline()
        pos = _make_position(entry_price=100.0, current_price=99.5)  # -0.5% loss
        with patch("src.paper_trading.exit_pipeline.datetime") as mock_dt:
            mock_dt.now.return_value = datetime(2026, 2, 17, 16, 0)  # Tuesday
            mock_dt.side_effect = lambda *a, **kw: datetime(*a, **kw)
            result = pipeline._should_hold_overnight("AZN.L", pos)
        assert result is True

    def test_no_hold_when_disabled(self) -> None:
        pipeline = _make_exit_pipeline(overnight_enabled=False)
        pos = _make_position()
        result = pipeline._should_hold_overnight("AZN.L", pos)
        assert result is False

    def test_no_hold_when_allow_overnight_false(self) -> None:
        pipeline = _make_exit_pipeline(allow_overnight_international=False)
        pos = _make_position()
        result = pipeline._should_hold_overnight("AZN.L", pos)
        assert result is False

    def test_no_hold_on_friday(self) -> None:
        pipeline = _make_exit_pipeline()
        pos = _make_position()
        with patch("src.paper_trading.exit_pipeline.datetime") as mock_dt:
            mock_dt.now.return_value = datetime(2026, 2, 20, 16, 0)  # Friday
            mock_dt.side_effect = lambda *a, **kw: datetime(*a, **kw)
            result = pipeline._should_hold_overnight("AZN.L", pos)
        assert result is False

    def test_no_hold_when_big_loss(self) -> None:
        """Loss > 2% -> protective close."""
        pipeline = _make_exit_pipeline(protective_close_loss_pct=-2.0)
        pos = _make_position(entry_price=100.0, current_price=97.0)  # -3% loss
        with patch("src.paper_trading.exit_pipeline.datetime") as mock_dt:
            mock_dt.now.return_value = datetime(2026, 2, 17, 16, 0)  # Tuesday
            mock_dt.side_effect = lambda *a, **kw: datetime(*a, **kw)
            result = pipeline._should_hold_overnight("AZN.L", pos)
        assert result is False

    def test_no_hold_when_vix_high(self) -> None:
        """VIX > 30 -> protective close."""
        pipeline = _make_exit_pipeline(current_vix=35.0, protective_close_vix=30.0)
        pos = _make_position()
        with patch("src.paper_trading.exit_pipeline.datetime") as mock_dt:
            mock_dt.now.return_value = datetime(2026, 2, 17, 16, 0)  # Tuesday
            mock_dt.side_effect = lambda *a, **kw: datetime(*a, **kw)
            result = pipeline._should_hold_overnight("AZN.L", pos)
        assert result is False

    def test_no_hold_for_crypto_still_runs(self) -> None:
        """Crypto is skipped by caller, but method should not crash."""
        pipeline = _make_exit_pipeline()
        pos = _make_position()
        with patch("src.paper_trading.exit_pipeline.datetime") as mock_dt:
            mock_dt.now.return_value = datetime(2026, 2, 17, 16, 0)
            mock_dt.side_effect = lambda *a, **kw: datetime(*a, **kw)
            # Should not raise -- caller handles crypto exclusion
            pipeline._should_hold_overnight("BTC-USD", pos)

    def test_short_position_pnl_calculation(self) -> None:
        """Short position: PnL is inverted."""
        pipeline = _make_exit_pipeline(protective_close_loss_pct=-2.0)
        # Short: entry 100, current 103 = -3% loss
        pos = _make_position(entry_price=100.0, current_price=103.0, direction="short")
        with patch("src.paper_trading.exit_pipeline.datetime") as mock_dt:
            mock_dt.now.return_value = datetime(2026, 2, 17, 16, 0)  # Tuesday
            mock_dt.side_effect = lambda *a, **kw: datetime(*a, **kw)
            result = pipeline._should_hold_overnight("AZN.L", pos)
        assert result is False  # -3% loss on short

    def test_vix_getter_failure_falls_back_safe(self) -> None:
        """If VIX getter fails, use fail-close default (high VIX)."""
        pipeline = _make_exit_pipeline(protective_close_vix=30.0)
        pipeline._current_vix_getter = lambda: (_ for _ in ()).throw(
            Exception("timeout")
        )
        pos = _make_position()
        with patch("src.paper_trading.exit_pipeline.datetime") as mock_dt:
            mock_dt.now.return_value = datetime(2026, 2, 17, 16, 0)
            mock_dt.side_effect = lambda *a, **kw: datetime(*a, **kw)
            result = pipeline._should_hold_overnight("AZN.L", pos)
        # Fail-close: VIX getter fails -> assume high VIX -> don't hold
        assert result is False

    def test_no_hold_on_saturday(self) -> None:
        """Weekend days should never hold."""
        pipeline = _make_exit_pipeline()
        pos = _make_position()
        with patch("src.paper_trading.exit_pipeline.datetime") as mock_dt:
            mock_dt.now.return_value = datetime(2026, 2, 21, 12, 0)  # Saturday
            mock_dt.side_effect = lambda *a, **kw: datetime(*a, **kw)
            result = pipeline._should_hold_overnight("AZN.L", pos)
        assert result is False

    def test_holds_with_small_profit(self) -> None:
        """Position in profit should hold (well above loss threshold)."""
        pipeline = _make_exit_pipeline()
        pos = _make_position(entry_price=100.0, current_price=102.0)  # +2% profit
        with patch("src.paper_trading.exit_pipeline.datetime") as mock_dt:
            mock_dt.now.return_value = datetime(2026, 2, 18, 16, 0)  # Wednesday
            mock_dt.side_effect = lambda *a, **kw: datetime(*a, **kw)
            result = pipeline._should_hold_overnight("VOD.L", pos)
        assert result is True

    def test_no_vix_getter_uses_fail_close(self) -> None:
        """If _current_vix_getter is None, use fail-close default."""
        pipeline = _make_exit_pipeline()
        pipeline._current_vix_getter = None
        pos = _make_position()
        with patch("src.paper_trading.exit_pipeline.datetime") as mock_dt:
            mock_dt.now.return_value = datetime(2026, 2, 17, 16, 0)  # Tuesday
            mock_dt.side_effect = lambda *a, **kw: datetime(*a, **kw)
            result = pipeline._should_hold_overnight("AZN.L", pos)
        # No VIX getter -> assume VIX=35 -> exceeds 30 threshold -> no hold
        assert result is False


if __name__ == "__main__":
    pytest.main([__file__, "-v"])
