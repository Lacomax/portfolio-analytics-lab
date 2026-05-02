"""Tests for the IBC supervisor flow inside ``paper_trader_v4``.

The supervisor escalates from passive reconnect attempts (handled by
``IBKRConnector.ensure_connected``) to an active IBC ``RESTART`` when:

1. We are NOT inside the IBKR daily auth-server reset window
   (06:55–07:20 UTC). During that window the auth server may transiently
   reject IBC's cached re-login; restarting then can cascade into a stuck
   "Unrecognized Username or Password" dialog.
2. The IB connection has been down for more than the threshold
   (``IBC_RESTART_AFTER_S = 300`` — five minutes).
3. We have not already attempted a RESTART recently
   (``IBC_RESTART_COOLDOWN_S = 1800`` — thirty minutes). This anti-spam
   guard exists because IBC's RESTART takes ~30–60 s to bring TWS back up
   and re-login; firing back-to-back RESTARTs creates a worse outage than
   the original disconnect.

These tests exercise the pure helpers (``_in_reset_window`` and
``_should_attempt_ibc_restart``) without spinning up the full
``PaperTraderV4`` — they live on the class but are time-pure.
"""

from __future__ import annotations

from datetime import UTC, datetime
from unittest.mock import MagicMock

import pytest

from paper_trader_v4 import (
    IBC_RESTART_AFTER_S,
    IBC_RESTART_COOLDOWN_S,
    _in_reset_window,
    _should_attempt_ibc_restart,
)


class TestResetWindow:
    """Tests for ``_in_reset_window`` — pure UTC-time predicate."""

    @pytest.mark.parametrize(
        ("hour", "minute", "expected"),
        [
            (6, 54, False),  # one minute before window opens
            (6, 55, True),  # window opens at 06:55 UTC
            (7, 0, True),  # peak of IBKR reset
            (7, 19, True),  # last minute inside window
            (7, 20, False),  # window closes at 07:20 UTC (exclusive)
            (12, 0, False),  # midday — definitely not in window
            (0, 0, False),  # midnight — not in window
            (23, 30, False),  # late night — not in window
        ],
    )
    def test_window_boundaries(self, hour: int, minute: int, expected: bool) -> None:
        now = datetime(2026, 5, 2, hour, minute, 0, tzinfo=UTC)
        assert _in_reset_window(now) is expected


class TestShouldAttemptIbcRestart:
    """Tests for the trigger predicate that decides when to call ``restart_ibc``."""

    def _connector(self, duration_s: float | None) -> MagicMock:
        c = MagicMock()
        c.disconnect_duration_s = duration_s
        return c

    def test_returns_false_when_connected(self) -> None:
        """No active disconnect → no restart."""
        connector = self._connector(duration_s=None)
        ok = _should_attempt_ibc_restart(
            connector=connector,
            now_ts=1_000_000.0,
            last_restart_ts=0.0,
            in_reset_window=False,
        )
        assert ok is False

    def test_returns_false_when_disconnect_below_threshold(self) -> None:
        """Outage shorter than ``IBC_RESTART_AFTER_S`` → wait, do not restart."""
        connector = self._connector(duration_s=IBC_RESTART_AFTER_S - 1)
        ok = _should_attempt_ibc_restart(
            connector=connector,
            now_ts=1_000_000.0,
            last_restart_ts=0.0,
            in_reset_window=False,
        )
        assert ok is False

    def test_returns_true_when_disconnect_exceeds_threshold(self) -> None:
        """Outage longer than threshold and outside reset window → restart."""
        connector = self._connector(duration_s=IBC_RESTART_AFTER_S + 1)
        ok = _should_attempt_ibc_restart(
            connector=connector,
            now_ts=1_000_000.0,
            last_restart_ts=0.0,
            in_reset_window=False,
        )
        assert ok is True

    def test_blocked_inside_reset_window(self) -> None:
        """Even with a long outage, do NOT restart inside the reset window —
        IBKR's auth server is the root cause; a restart there can make it worse."""
        connector = self._connector(duration_s=IBC_RESTART_AFTER_S + 600)
        ok = _should_attempt_ibc_restart(
            connector=connector,
            now_ts=1_000_000.0,
            last_restart_ts=0.0,
            in_reset_window=True,
        )
        assert ok is False

    def test_blocked_by_cooldown_after_recent_restart(self) -> None:
        """Anti-spam: if we restarted < ``IBC_RESTART_COOLDOWN_S`` ago, hold off."""
        now = 1_000_000.0
        connector = self._connector(duration_s=IBC_RESTART_AFTER_S + 60)
        ok = _should_attempt_ibc_restart(
            connector=connector,
            now_ts=now,
            last_restart_ts=now - (IBC_RESTART_COOLDOWN_S - 1),
            in_reset_window=False,
        )
        assert ok is False

    def test_allowed_after_cooldown_expires(self) -> None:
        now = 1_000_000.0
        connector = self._connector(duration_s=IBC_RESTART_AFTER_S + 60)
        ok = _should_attempt_ibc_restart(
            connector=connector,
            now_ts=now,
            last_restart_ts=now - (IBC_RESTART_COOLDOWN_S + 1),
            in_reset_window=False,
        )
        assert ok is True
