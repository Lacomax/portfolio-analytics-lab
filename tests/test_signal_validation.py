"""
Tests for signal validation module.

FIX (2026-02-05): Created to test signal validation before caching.
"""

from src.signals.validation import (
    is_valid_signal,
    sanitize_signal,
    validate_signal,
)


class TestValidateSignal:
    """Tests for validate_signal function."""

    def test_valid_long_signal(self):
        """Valid long signal should pass validation."""
        signal = {
            "symbol": "AAPL",
            "score": 45.0,
            "direction": "LONG",
            "entry_quality": "GOOD",
            "price": 150.0,
            "stop_loss": 145.0,
            "target": 160.0,
            "risk_reward": 2.0,
        }
        assert validate_signal(signal) is True

    def test_valid_short_signal(self):
        """Valid short signal should pass validation."""
        signal = {
            "symbol": "AAPL",
            "score": -55.0,
            "direction": "SHORT",
            "entry_quality": "EXCELLENT",
            "price": 150.0,
            "stop_loss": 155.0,
            "target": 140.0,
            "risk_reward": 2.0,
        }
        assert validate_signal(signal) is True

    def test_valid_neutral_signal(self):
        """Neutral signal should pass validation."""
        signal = {
            "symbol": "AAPL",
            "score": 5.0,
            "direction": "NEUTRAL",
            "entry_quality": "POOR",
            "price": 150.0,
        }
        assert validate_signal(signal) is True

    def test_reject_nan_score(self):
        """Signal with NaN score should be rejected."""
        signal = {
            "symbol": "AAPL",
            "score": float("nan"),
            "direction": "LONG",
            "entry_quality": "GOOD",
            "price": 150.0,
        }
        assert validate_signal(signal, log_rejections=False) is False

    def test_reject_none_score(self):
        """Signal with None score should be rejected."""
        signal = {
            "symbol": "AAPL",
            "score": None,
            "direction": "LONG",
            "entry_quality": "GOOD",
            "price": 150.0,
        }
        assert validate_signal(signal, log_rejections=False) is False

    def test_reject_inf_score(self):
        """Signal with infinity score should be rejected."""
        signal = {
            "symbol": "AAPL",
            "score": float("inf"),
            "direction": "LONG",
            "entry_quality": "GOOD",
            "price": 150.0,
        }
        assert validate_signal(signal, log_rejections=False) is False

    def test_reject_score_out_of_range_high(self):
        """Signal with score > 100 should be rejected."""
        signal = {
            "symbol": "AAPL",
            "score": 150.0,
            "direction": "STRONG_LONG",
            "entry_quality": "EXCELLENT",
            "price": 150.0,
        }
        assert validate_signal(signal, log_rejections=False) is False

    def test_reject_score_out_of_range_low(self):
        """Signal with score < -100 should be rejected."""
        signal = {
            "symbol": "AAPL",
            "score": -150.0,
            "direction": "STRONG_SHORT",
            "entry_quality": "EXCELLENT",
            "price": 150.0,
        }
        assert validate_signal(signal, log_rejections=False) is False

    def test_reject_invalid_direction(self):
        """Signal with invalid direction should be rejected."""
        signal = {
            "symbol": "AAPL",
            "score": 45.0,
            "direction": "BUY",  # Invalid
            "entry_quality": "GOOD",
            "price": 150.0,
        }
        assert validate_signal(signal, log_rejections=False) is False

    def test_reject_invalid_entry_quality(self):
        """Signal with invalid entry quality should be rejected."""
        signal = {
            "symbol": "AAPL",
            "score": 45.0,
            "direction": "LONG",
            "entry_quality": "GREAT",  # Invalid
            "price": 150.0,
        }
        assert validate_signal(signal, log_rejections=False) is False

    def test_reject_nan_price(self):
        """Signal with NaN price should be rejected."""
        signal = {
            "symbol": "AAPL",
            "score": 45.0,
            "direction": "LONG",
            "entry_quality": "GOOD",
            "price": float("nan"),
        }
        assert validate_signal(signal, log_rejections=False) is False

    def test_reject_zero_price(self):
        """Signal with zero price should be rejected."""
        signal = {
            "symbol": "AAPL",
            "score": 45.0,
            "direction": "LONG",
            "entry_quality": "GOOD",
            "price": 0.0,
        }
        assert validate_signal(signal, log_rejections=False) is False

    def test_reject_negative_price(self):
        """Signal with negative price should be rejected."""
        signal = {
            "symbol": "AAPL",
            "score": 45.0,
            "direction": "LONG",
            "entry_quality": "GOOD",
            "price": -10.0,
        }
        assert validate_signal(signal, log_rejections=False) is False

    def test_reject_nan_stop_loss(self):
        """Signal with NaN stop_loss should be rejected."""
        signal = {
            "symbol": "AAPL",
            "score": 45.0,
            "direction": "LONG",
            "entry_quality": "GOOD",
            "price": 150.0,
            "stop_loss": float("nan"),
        }
        assert validate_signal(signal, log_rejections=False) is False

    def test_reject_nan_target(self):
        """Signal with NaN target should be rejected."""
        signal = {
            "symbol": "AAPL",
            "score": 45.0,
            "direction": "LONG",
            "entry_quality": "GOOD",
            "price": 150.0,
            "target": float("nan"),
        }
        assert validate_signal(signal, log_rejections=False) is False

    def test_reject_nan_risk_reward(self):
        """Signal with NaN risk_reward should be rejected."""
        signal = {
            "symbol": "AAPL",
            "score": 45.0,
            "direction": "LONG",
            "entry_quality": "GOOD",
            "price": 150.0,
            "risk_reward": float("nan"),
        }
        assert validate_signal(signal, log_rejections=False) is False

    def test_reject_rr_out_of_range_strict(self):
        """Signal with R:R out of range should be rejected in strict mode."""
        signal = {
            "symbol": "AAPL",
            "score": 45.0,
            "direction": "LONG",
            "entry_quality": "GOOD",
            "price": 150.0,
            "stop_loss": 145.0,
            "target": 160.0,
            "risk_reward": 15.0,  # Too high
        }
        assert validate_signal(signal, strict=True, log_rejections=False) is False

    def test_allow_rr_out_of_range_nonstrict(self):
        """Signal with R:R out of range should pass in non-strict mode."""
        signal = {
            "symbol": "AAPL",
            "score": 45.0,
            "direction": "LONG",
            "entry_quality": "GOOD",
            "price": 150.0,
            "stop_loss": 145.0,
            "target": 160.0,
            "risk_reward": 15.0,  # Too high but allowed
        }
        assert validate_signal(signal, strict=False, log_rejections=False) is True

    def test_reject_long_stop_above_price(self):
        """Long signal with stop above price should be rejected."""
        signal = {
            "symbol": "AAPL",
            "score": 45.0,
            "direction": "LONG",
            "entry_quality": "GOOD",
            "price": 150.0,
            "stop_loss": 155.0,  # Stop above price for long
            "target": 160.0,
            "risk_reward": 2.0,
        }
        assert validate_signal(signal, strict=True, log_rejections=False) is False

    def test_reject_long_target_below_price(self):
        """Long signal with target below price should be rejected."""
        signal = {
            "symbol": "AAPL",
            "score": 45.0,
            "direction": "LONG",
            "entry_quality": "GOOD",
            "price": 150.0,
            "stop_loss": 145.0,
            "target": 140.0,  # Target below price for long
            "risk_reward": 2.0,
        }
        assert validate_signal(signal, strict=True, log_rejections=False) is False

    def test_reject_short_stop_below_price(self):
        """Short signal with stop below price should be rejected."""
        signal = {
            "symbol": "AAPL",
            "score": -45.0,
            "direction": "SHORT",
            "entry_quality": "GOOD",
            "price": 150.0,
            "stop_loss": 145.0,  # Stop below price for short
            "target": 140.0,
            "risk_reward": 2.0,
        }
        assert validate_signal(signal, strict=True, log_rejections=False) is False

    def test_reject_short_target_above_price(self):
        """Short signal with target above price should be rejected."""
        signal = {
            "symbol": "AAPL",
            "score": -45.0,
            "direction": "SHORT",
            "entry_quality": "GOOD",
            "price": 150.0,
            "stop_loss": 155.0,
            "target": 160.0,  # Target above price for short
            "risk_reward": 2.0,
        }
        assert validate_signal(signal, strict=True, log_rejections=False) is False

    def test_accept_entry_price_field(self):
        """Signal using 'entry_price' instead of 'price' should work."""
        signal = {
            "symbol": "AAPL",
            "score": 45.0,
            "direction": "LONG",
            "entry_quality": "GOOD",
            "entry_price": 150.0,  # Using entry_price
            "stop_loss": 145.0,
            "target": 160.0,
            "risk_reward": 2.0,
        }
        assert validate_signal(signal) is True

    def test_reject_none_signal(self):
        """None signal should be rejected."""
        assert validate_signal(None, log_rejections=False) is False

    def test_reject_non_dict_signal(self):
        """Non-dict signal should be rejected."""
        assert validate_signal("not a signal", log_rejections=False) is False


class TestIsValidSignal:
    """Tests for is_valid_signal function (non-strict quick check)."""

    def test_valid_signal(self):
        """Valid signal should pass."""
        signal = {
            "score": 45.0,
            "direction": "LONG",
            "entry_quality": "GOOD",
            "price": 150.0,
        }
        assert is_valid_signal(signal) is True

    def test_invalid_signal(self):
        """Invalid signal should fail."""
        signal = {
            "score": float("nan"),
            "direction": "LONG",
            "entry_quality": "GOOD",
            "price": 150.0,
        }
        assert is_valid_signal(signal) is False


class TestSanitizeSignal:
    """Tests for sanitize_signal function."""

    def test_sanitize_valid_signal(self):
        """Valid signal should pass through unchanged."""
        signal = {
            "symbol": "AAPL",
            "score": 45.0,
            "direction": "LONG",
            "entry_quality": "GOOD",
            "price": 150.0,
            "stop_loss": 145.0,
            "target": 160.0,
            "risk_reward": 2.0,
        }
        result = sanitize_signal(signal)
        assert result is not None
        assert result["score"] == 45.0

    def test_sanitize_removes_nan_optional(self):
        """NaN in optional fields should be removed."""
        signal = {
            "score": 45.0,
            "direction": "LONG",
            "entry_quality": "GOOD",
            "price": 150.0,
            "atr": float("nan"),  # Should be removed
        }
        result = sanitize_signal(signal)
        assert result is not None
        assert "atr" not in result

    def test_sanitize_fixes_entry_quality(self):
        """Invalid entry_quality should be fixed based on score."""
        signal = {
            "score": 65.0,
            "direction": "STRONG_LONG",
            "entry_quality": "INVALID",  # Should be fixed
            "price": 150.0,
        }
        result = sanitize_signal(signal)
        assert result is not None
        assert result["entry_quality"] == "EXCELLENT"  # Based on score >= 60

    def test_sanitize_returns_none_for_nan_score(self):
        """NaN score cannot be sanitized."""
        signal = {
            "score": float("nan"),
            "direction": "LONG",
            "entry_quality": "GOOD",
            "price": 150.0,
        }
        result = sanitize_signal(signal)
        assert result is None

    def test_sanitize_returns_none_for_invalid_direction(self):
        """Invalid direction cannot be sanitized."""
        signal = {
            "score": 45.0,
            "direction": "INVALID",
            "entry_quality": "GOOD",
            "price": 150.0,
        }
        result = sanitize_signal(signal)
        assert result is None

    def test_sanitize_returns_none_for_none_signal(self):
        """None signal returns None."""
        assert sanitize_signal(None) is None


class TestEdgeCases:
    """Test edge cases and boundary conditions."""

    def test_score_exactly_100(self):
        """Score of exactly 100 should be valid."""
        signal = {
            "score": 100.0,
            "direction": "STRONG_LONG",
            "entry_quality": "EXCELLENT",
            "price": 150.0,
        }
        assert validate_signal(signal) is True

    def test_score_exactly_minus_100(self):
        """Score of exactly -100 should be valid."""
        signal = {
            "score": -100.0,
            "direction": "STRONG_SHORT",
            "entry_quality": "EXCELLENT",
            "price": 150.0,
        }
        assert validate_signal(signal) is True

    def test_score_exactly_0(self):
        """Score of exactly 0 should be valid."""
        signal = {
            "score": 0.0,
            "direction": "NEUTRAL",
            "entry_quality": "POOR",
            "price": 150.0,
        }
        assert validate_signal(signal) is True

    def test_rr_at_minimum(self):
        """R:R at minimum threshold (0.5) should be valid."""
        signal = {
            "score": 45.0,
            "direction": "LONG",
            "entry_quality": "FAIR",
            "price": 150.0,
            "stop_loss": 145.0,
            "target": 152.5,
            "risk_reward": 0.5,
        }
        assert validate_signal(signal, strict=True) is True

    def test_rr_at_maximum(self):
        """R:R at maximum threshold (10.0) should be valid."""
        signal = {
            "score": 45.0,
            "direction": "LONG",
            "entry_quality": "EXCELLENT",
            "price": 150.0,
            "stop_loss": 149.0,
            "target": 160.0,
            "risk_reward": 10.0,
        }
        assert validate_signal(signal, strict=True) is True

    def test_very_small_price(self):
        """Very small but positive price should be valid."""
        signal = {
            "score": 45.0,
            "direction": "LONG",
            "entry_quality": "GOOD",
            "price": 0.0001,  # Penny stock or crypto
            "stop_loss": 0.00008,
            "target": 0.00015,
            "risk_reward": 2.5,
        }
        assert validate_signal(signal) is True
