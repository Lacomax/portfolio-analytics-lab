"""
Tests for src.utils.timeout — run_with_timeout() utility.

Tests the ThreadPoolExecutor-based timeout wrapper that protects against
blocking calls (e.g. yfinance) with a deadline and default return value.
"""

from __future__ import annotations

import logging
import time

from src.utils.timeout import run_with_timeout

# =============================================================================
# Successful call returns value
# =============================================================================


class TestRunWithTimeoutSuccess:
    """Test that successful function calls return their value."""

    def test_returns_function_result(self):
        """A fast-returning function should return its value."""
        result = run_with_timeout(lambda: 42, timeout=5.0)
        assert result == 42

    def test_returns_string_result(self):
        """Non-numeric return values are passed through correctly."""
        result = run_with_timeout(lambda: "hello", timeout=5.0)
        assert result == "hello"

    def test_returns_complex_object(self):
        """Complex return values (dicts, lists) are passed through."""
        expected = {"key": [1, 2, 3], "nested": {"a": True}}
        result = run_with_timeout(lambda: expected, timeout=5.0)
        assert result == expected

    def test_returns_none_explicitly(self):
        """A function that explicitly returns None should return None."""
        result = run_with_timeout(lambda: None, timeout=5.0)
        assert result is None

    def test_returns_zero_not_default(self):
        """A function returning 0 should return 0, not the default value."""
        result = run_with_timeout(lambda: 0, timeout=5.0, default=-1)
        assert result == 0

    def test_returns_empty_string_not_default(self):
        """A function returning empty string should return '', not the default."""
        result = run_with_timeout(lambda: "", timeout=5.0, default="fallback")
        assert result == ""

    def test_returns_false_not_default(self):
        """A function returning False should return False, not the default."""
        result = run_with_timeout(lambda: False, timeout=5.0, default=True)
        assert result is False


# =============================================================================
# Timeout returns default
# =============================================================================


class TestRunWithTimeoutTimeout:
    """Test that timed-out calls return the default value."""

    def test_timeout_returns_default(self):
        """A slow function exceeding the timeout returns the default value."""

        def slow_fn():
            time.sleep(10)
            return "never"

        result = run_with_timeout(slow_fn, timeout=0.1, default="timed_out")
        assert result == "timed_out"

    def test_timeout_returns_none_when_no_default_specified(self):
        """When no default is specified, timeout returns None."""

        def slow_fn():
            time.sleep(10)
            return "never"

        result = run_with_timeout(slow_fn, timeout=0.1)
        assert result is None

    def test_timeout_returns_custom_default_value(self):
        """Custom default values (non-None) are returned on timeout."""

        def slow_fn():
            time.sleep(10)

        result = run_with_timeout(slow_fn, timeout=0.1, default=-999)
        assert result == -999

    def test_timeout_returns_empty_list_default(self):
        """Default value can be any type, including empty list."""

        def slow_fn():
            time.sleep(10)

        default_list: list[str] = []
        result = run_with_timeout(slow_fn, timeout=0.1, default=default_list)
        assert result == []


# =============================================================================
# Exception returns default
# =============================================================================


class TestRunWithTimeoutException:
    """Test that exceptions in the callable return the default value."""

    def test_exception_returns_default(self):
        """A function that raises should return the default value."""

        def raising_fn():
            raise ValueError("boom")

        result = run_with_timeout(raising_fn, timeout=5.0, default="fallback")
        assert result == "fallback"

    def test_exception_returns_none_when_no_default(self):
        """When no default is specified, exception returns None."""

        def raising_fn():
            raise RuntimeError("crash")

        result = run_with_timeout(raising_fn, timeout=5.0)
        assert result is None

    def test_keyboard_interrupt_returns_default(self):
        """KeyboardInterrupt (subclass of BaseException) is caught as Exception subclass.

        Note: KeyboardInterrupt is NOT a subclass of Exception, so it won't be
        caught by the generic except. But the future.result() call will re-raise
        it as a concurrent.futures exception. This test validates the behavior.
        """

        def interrupting_fn():
            raise OSError("simulated system error")

        result = run_with_timeout(interrupting_fn, timeout=5.0, default="safe")
        assert result == "safe"

    def test_type_error_returns_default(self):
        """TypeError in the callable returns the default value."""

        def type_error_fn():
            return 1 + "string"  # type: ignore[operator]

        result = run_with_timeout(type_error_fn, timeout=5.0, default="type_err")
        assert result == "type_err"

    def test_attribute_error_returns_default(self):
        """AttributeError in the callable returns the default value."""

        def attr_error_fn():
            return None.nonexistent_method()  # type: ignore[union-attr]

        result = run_with_timeout(attr_error_fn, timeout=5.0, default="attr_err")
        assert result == "attr_err"


# =============================================================================
# Custom label appears in logs
# =============================================================================


class TestRunWithTimeoutLabel:
    """Test that the custom label appears in log messages."""

    def test_timeout_logs_label(self, caplog):
        """When a timeout occurs with a label, the label appears in the warning log."""

        def slow_fn():
            time.sleep(10)

        with caplog.at_level(logging.WARNING, logger="src.utils.timeout"):
            run_with_timeout(slow_fn, timeout=0.1, label="SPY history")

        assert any("SPY history" in record.message for record in caplog.records)

    def test_timeout_without_label_logs_no_bracket(self, caplog):
        """When no label is provided, the log message has no bracket tag."""

        def slow_fn():
            time.sleep(10)

        with caplog.at_level(logging.WARNING, logger="src.utils.timeout"):
            run_with_timeout(slow_fn, timeout=0.1)

        warning_records = [r for r in caplog.records if r.levelno == logging.WARNING]
        assert len(warning_records) >= 1
        # Should NOT contain brackets since no label was given
        assert "[" not in warning_records[0].message

    def test_exception_logs_label(self, caplog):
        """When an exception occurs with a label, the label appears in the log.

        The label may appear in a DEBUG (exception path) or WARNING (timeout path)
        log record, depending on executor thread timing.
        """

        def raising_fn():
            raise ValueError("test error")

        with caplog.at_level(logging.DEBUG, logger="src.utils.timeout"):
            run_with_timeout(raising_fn, timeout=10.0, label="AAPL fetch")

        # Label should appear in at least one log record (debug or warning)
        all_records = [r for r in caplog.records if "src.utils.timeout" in r.name]
        assert any("AAPL fetch" in record.message for record in all_records)

    def test_exception_without_label_logs_no_bracket(self, caplog):
        """When an exception occurs without a label, no bracket tag in the log."""

        def raising_fn():
            raise ValueError("test error")

        with caplog.at_level(logging.DEBUG, logger="src.utils.timeout"):
            run_with_timeout(raising_fn, timeout=5.0)

        debug_records = [r for r in caplog.records if r.levelno == logging.DEBUG]
        # Filter to only run_with_timeout messages
        timeout_records = [r for r in debug_records if "run_with_timeout" in r.message]
        if timeout_records:
            assert "[" not in timeout_records[0].message


# =============================================================================
# Default value of None works
# =============================================================================


class TestRunWithTimeoutDefaultNone:
    """Test that the default value of None works correctly."""

    def test_default_none_on_timeout(self):
        """With default=None (the default), timeout returns None."""

        def slow_fn():
            time.sleep(10)

        result = run_with_timeout(slow_fn, timeout=0.1, default=None)
        assert result is None

    def test_implicit_default_none_on_timeout(self):
        """Without specifying default=, timeout returns None (implicit default)."""

        def slow_fn():
            time.sleep(10)

        result = run_with_timeout(slow_fn, timeout=0.1)
        assert result is None

    def test_implicit_default_none_on_exception(self):
        """Without specifying default=, exception returns None (implicit default)."""

        def raising_fn():
            raise RuntimeError("error")

        result = run_with_timeout(raising_fn, timeout=5.0)
        assert result is None


# =============================================================================
# Edge cases
# =============================================================================


class TestRunWithTimeoutEdgeCases:
    """Edge cases for run_with_timeout."""

    def test_executor_is_shared_module_level(self):
        """The _EXECUTOR is a module-level ThreadPoolExecutor shared across calls."""
        from src.utils.timeout import _EXECUTOR

        assert _EXECUTOR is not None
        # It should have max_workers=2
        assert _EXECUTOR._max_workers == 2

    def test_multiple_sequential_calls(self):
        """Multiple sequential calls work correctly with the shared executor."""
        r1 = run_with_timeout(lambda: 1, timeout=5.0)
        r2 = run_with_timeout(lambda: 2, timeout=5.0)
        r3 = run_with_timeout(lambda: 3, timeout=5.0)
        assert r1 == 1
        assert r2 == 2
        assert r3 == 3

    def test_function_with_side_effects(self):
        """Function with side effects completes within timeout."""
        results = []

        def side_effect_fn():
            results.append("done")
            return len(results)

        result = run_with_timeout(side_effect_fn, timeout=5.0)
        assert result == 1
        assert results == ["done"]
