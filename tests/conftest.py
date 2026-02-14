"""
Shared test configuration and fixtures.
"""

import sys
from unittest.mock import AsyncMock, MagicMock

import pytest


@pytest.fixture
def mock_telegram_daemon():
    """Fixture that injects a mock telegram_daemon module into sys.modules.

    Saves the original module (if any) and restores it after the test.
    This prevents cross-test contamination where the mock would replace
    the real telegram_daemon module for tests that need it (e.g.,
    test_telegram_daemon.py).

    Returns the mock async_read_json so tests can configure return values.
    """
    original = sys.modules.get("telegram_daemon")
    mock_module = MagicMock()
    mock_read_json = AsyncMock(return_value=None)
    mock_module.async_read_json = mock_read_json
    sys.modules["telegram_daemon"] = mock_module

    yield mock_read_json

    # Restore original module (or remove mock if there was none)
    if original is not None:
        sys.modules["telegram_daemon"] = original
    else:
        sys.modules.pop("telegram_daemon", None)
