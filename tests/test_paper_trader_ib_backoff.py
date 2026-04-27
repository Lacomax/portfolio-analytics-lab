"""Tests for _connect_ib_with_backoff retry logic.

Cold-start race regression: TWS GUI loads before its API socket is ready.
Without the backoff loop, paper_trader_v4 abandons after IBKRConnector's
internal 5-round attempt (~2 min) and runs paper-only until manual restart.
"""

from __future__ import annotations

import logging
from collections.abc import Callable
from unittest.mock import MagicMock, patch

import pytest


def _make_connector_factory(*, success_after: int) -> tuple[Callable[..., MagicMock], list[int]]:
    """Build a fake IBKRConnector factory where ``connect()`` succeeds on attempt N.

    Returns the factory plus a single-element list holding the call counter
    (so tests can read it after the run).
    """
    call_count = [0]

    def _factory(*, host: str, port: int, client_id: int) -> MagicMock:
        call_count[0] += 1
        mock = MagicMock()
        succeeds = call_count[0] >= success_after
        mock.connect.return_value = succeeds
        mock.is_connected.return_value = succeeds
        return mock

    return _factory, call_count


@pytest.fixture
def sleep_recorder() -> tuple[Callable[[float], None], list[float]]:
    """Track sleep durations without actually waiting."""
    calls: list[float] = []

    def _sleep(d: float) -> None:
        calls.append(d)

    return _sleep, calls


def test_connect_succeeds_on_first_attempt(
    sleep_recorder: tuple[Callable[[float], None], list[float]],
) -> None:
    """No sleeps occur when the first connect succeeds."""
    sleep_fn, sleep_calls = sleep_recorder
    factory, count = _make_connector_factory(success_after=1)
    with patch("src.ibkr.connector.IBKRConnector", factory):
        from paper_trader_v4 import _connect_ib_with_backoff

        connector, attempt, elapsed = _connect_ib_with_backoff(
            host="127.0.0.1",
            port=7497,
            client_id=10,
            logger=logging.getLogger("test"),
            sleep_fn=sleep_fn,
        )
    assert connector is not None
    assert attempt == 1
    assert elapsed == 0
    assert sleep_calls == []
    assert count[0] == 1


def test_connect_succeeds_on_third_attempt(
    sleep_recorder: tuple[Callable[[float], None], list[float]],
) -> None:
    """Two failures then success: backoff schedule is 5s, 10s."""
    sleep_fn, sleep_calls = sleep_recorder
    factory, count = _make_connector_factory(success_after=3)
    with patch("src.ibkr.connector.IBKRConnector", factory):
        from paper_trader_v4 import _connect_ib_with_backoff

        connector, attempt, elapsed = _connect_ib_with_backoff(
            host="127.0.0.1",
            port=7497,
            client_id=10,
            logger=logging.getLogger("test"),
            sleep_fn=sleep_fn,
        )
    assert connector is not None
    assert attempt == 3
    assert elapsed == 15
    assert sleep_calls == [5, 10]
    assert count[0] == 3


def test_backoff_schedule_caps_at_60(
    sleep_recorder: tuple[Callable[[float], None], list[float]],
) -> None:
    """Schedule is 5, 10, 20, 40, 60, 60, 60, ..."""
    sleep_fn, sleep_calls = sleep_recorder
    factory, _ = _make_connector_factory(success_after=10)
    with patch("src.ibkr.connector.IBKRConnector", factory):
        from paper_trader_v4 import _connect_ib_with_backoff

        _, attempt, _ = _connect_ib_with_backoff(
            host="127.0.0.1",
            port=7497,
            client_id=10,
            logger=logging.getLogger("test"),
            sleep_fn=sleep_fn,
        )
    assert attempt == 10
    # 9 sleeps before the 10th attempt succeeds
    assert sleep_calls == [5, 10, 20, 40, 60, 60, 60, 60, 60]


def test_connect_abandons_after_budget_exhausted(
    sleep_recorder: tuple[Callable[[float], None], list[float]],
) -> None:
    """When connect never succeeds within max_wait_sec, returns None."""
    sleep_fn, sleep_calls = sleep_recorder
    factory, _ = _make_connector_factory(success_after=999)
    with patch("src.ibkr.connector.IBKRConnector", factory):
        from paper_trader_v4 import _connect_ib_with_backoff

        connector, attempt, elapsed = _connect_ib_with_backoff(
            host="127.0.0.1",
            port=7497,
            client_id=10,
            logger=logging.getLogger("test"),
            max_wait_sec=600,
            sleep_fn=sleep_fn,
        )
    assert connector is None
    # Schedule reaches the 60s cap by the 5th sleep
    assert sleep_calls[:5] == [5, 10, 20, 40, 60]
    # Total sleep time should not exceed the budget
    assert sum(sleep_calls) <= 600
    # Should have attempted significantly more than the old 5-round limit
    assert attempt > 5
    assert elapsed <= 600


def test_short_budget_exits_early(
    sleep_recorder: tuple[Callable[[float], None], list[float]],
) -> None:
    """Budget shorter than the first backoff still returns cleanly."""
    sleep_fn, sleep_calls = sleep_recorder
    factory, _ = _make_connector_factory(success_after=999)
    with patch("src.ibkr.connector.IBKRConnector", factory):
        from paper_trader_v4 import _connect_ib_with_backoff

        connector, attempt, elapsed = _connect_ib_with_backoff(
            host="127.0.0.1",
            port=7497,
            client_id=10,
            logger=logging.getLogger("test"),
            max_wait_sec=3,  # less than the first 5s backoff
            sleep_fn=sleep_fn,
        )
    assert connector is None
    # First attempt fails, backoff capped to remaining budget (3s)
    # Then loop exits because elapsed (3) is no longer < max_wait_sec (3)
    assert attempt == 1
    assert sleep_calls == [3]
    assert elapsed == 3


def test_logger_records_retry_messages(
    sleep_recorder: tuple[Callable[[float], None], list[float]],
    caplog: pytest.LogCaptureFixture,
) -> None:
    """Each retry attempt + final outcome are logged at INFO/WARNING."""
    sleep_fn, _ = sleep_recorder
    factory, _ = _make_connector_factory(success_after=2)
    test_logger = logging.getLogger("paper_trader_v4_test")
    test_logger.propagate = True
    with (
        caplog.at_level(logging.INFO, logger="paper_trader_v4_test"),
        patch("src.ibkr.connector.IBKRConnector", factory),
    ):
        from paper_trader_v4 import _connect_ib_with_backoff

        _connect_ib_with_backoff(
            host="127.0.0.1",
            port=7497,
            client_id=10,
            logger=test_logger,
            sleep_fn=sleep_fn,
        )
    messages = [r.message for r in caplog.records]
    # First retry log + connection log on success
    assert any("retrying in 5s" in m for m in messages)
    assert any("IB connected on attempt 2" in m for m in messages)
