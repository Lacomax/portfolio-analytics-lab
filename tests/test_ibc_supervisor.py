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
    IBC_HARDKILL_AFTER_S,
    IBC_HARDKILL_COOLDOWN_S,
    IBC_RESTART_AFTER_S,
    IBC_RESTART_COOLDOWN_S,
    _ib_connection_transition,
    _in_reset_window,
    _should_attempt_hard_kill,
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


class TestIbConnectionTransition:
    """Tests for ``_ib_connection_transition`` — pure helper that decides
    which Telegram alert to emit based on the user's last-known state.

    Drives the main loop's IB-status notifications. The previous logic
    compared ``is_connected`` (status-based, set only by disconnect events)
    with ``ensure_connected()`` (return-based, can be False during the
    cooldown window even when the connection is healthy). That mismatch
    led to the 2026-05-03 incident: 3 false "IB DISCONNECTED" alerts
    followed by no "IB RECONNECTED" — because the status never actually
    changed.

    The fix tracks what the user has been told (``last_notified``) and
    only fires when that mental model needs to be reconciled with the
    current usability.
    """

    def test_first_call_connected_does_not_notify(self) -> None:
        """No prior state, currently connected: no alert (initial state)."""
        result = _ib_connection_transition(last_notified=None, currently_usable=True)
        assert result is None

    def test_first_call_disconnected_does_not_notify(self) -> None:
        """No prior state, currently disconnected: no alert. The first
        observation establishes the baseline; the user does not need a
        startup message saying 'IB is currently down' — startup banners
        already carry that info."""
        result = _ib_connection_transition(last_notified=None, currently_usable=False)
        assert result is None

    def test_connected_to_disconnected_emits_disconnected(self) -> None:
        """User was last told 'connected'; now usability is False → alert."""
        result = _ib_connection_transition(last_notified="connected", currently_usable=False)
        assert result == "disconnected"

    def test_disconnected_to_connected_emits_reconnected(self) -> None:
        """User was last told 'disconnected'; now usable → reconnected alert."""
        result = _ib_connection_transition(last_notified="disconnected", currently_usable=True)
        assert result == "reconnected"

    def test_steady_connected_no_notification(self) -> None:
        """User already informed of healthy connection, still healthy."""
        result = _ib_connection_transition(last_notified="connected", currently_usable=True)
        assert result is None

    def test_steady_disconnected_no_notification(self) -> None:
        """User already informed of bad connection, still bad — no spam."""
        result = _ib_connection_transition(last_notified="disconnected", currently_usable=False)
        assert result is None


class TestShouldAttemptHardKill:
    """Tests for ``_should_attempt_hard_kill`` — last-resort recovery predicate.

    Triggers when the soft RESTART path has already failed and the outage
    is now long enough to justify a process kill. Empirical incident
    2026-05-05 06:52-07:59 UTC: ``restart_ibc()`` returned False at 07:07
    (CommandServer timeout) and again at 07:40 ("ERROR RESTART already in
    progress") because IBC was wedged on a Java AWT modal dialog
    ("Unrecognized Username or Password" — IbcAlpha/IBC #345). Only an
    OS-level kill of the JVM, followed by a fresh ``StartTWS.bat`` launch,
    can recover that state.
    """

    def _connector(self, duration_s: float | None) -> MagicMock:
        c = MagicMock()
        c.disconnect_duration_s = duration_s
        return c

    def test_returns_false_when_connected(self) -> None:
        """No active disconnect → no hard-kill."""
        connector = self._connector(duration_s=None)
        ok = _should_attempt_hard_kill(
            connector=connector,
            now_ts=1_000_000.0,
            last_hardkill_ts=0.0,
            soft_restart_failures=2,
            in_reset_window=False,
        )
        assert ok is False

    def test_returns_false_below_threshold(self) -> None:
        """Disconnect shorter than ``IBC_HARDKILL_AFTER_S`` → wait."""
        connector = self._connector(duration_s=IBC_HARDKILL_AFTER_S - 1)
        ok = _should_attempt_hard_kill(
            connector=connector,
            now_ts=1_000_000.0,
            last_hardkill_ts=0.0,
            soft_restart_failures=2,
            in_reset_window=False,
        )
        assert ok is False

    def test_returns_false_when_no_soft_restart_failed(self) -> None:
        """Hard-kill is the *escalation* path — must NOT fire if soft RESTART
        was never attempted. The bot should always try the gentler option
        first; only if it failed does the heavy hammer come out."""
        connector = self._connector(duration_s=IBC_HARDKILL_AFTER_S + 60)
        ok = _should_attempt_hard_kill(
            connector=connector,
            now_ts=1_000_000.0,
            last_hardkill_ts=0.0,
            soft_restart_failures=0,
            in_reset_window=False,
        )
        assert ok is False

    def test_fires_when_soft_failed_and_threshold_exceeded(self) -> None:
        """All conditions met: long disconnect + soft RESTART failed + outside
        reset window + cooldown clear → hard-kill goes."""
        connector = self._connector(duration_s=IBC_HARDKILL_AFTER_S + 60)
        ok = _should_attempt_hard_kill(
            connector=connector,
            now_ts=1_000_000.0,
            last_hardkill_ts=0.0,
            soft_restart_failures=1,
            in_reset_window=False,
        )
        assert ok is True

    def test_blocked_inside_reset_window(self) -> None:
        """Same reset-window block as soft RESTART — IBKR auth server is the
        root cause, restarting our side just thrashes."""
        connector = self._connector(duration_s=IBC_HARDKILL_AFTER_S + 600)
        ok = _should_attempt_hard_kill(
            connector=connector,
            now_ts=1_000_000.0,
            last_hardkill_ts=0.0,
            soft_restart_failures=2,
            in_reset_window=True,
        )
        assert ok is False

    def test_blocked_by_cooldown(self) -> None:
        """Anti-spam: a hard-kill takes 30-60 s for TWS to come back; we must
        not fire another within the cooldown."""
        now = 1_000_000.0
        connector = self._connector(duration_s=IBC_HARDKILL_AFTER_S + 60)
        ok = _should_attempt_hard_kill(
            connector=connector,
            now_ts=now,
            last_hardkill_ts=now - (IBC_HARDKILL_COOLDOWN_S - 1),
            soft_restart_failures=2,
            in_reset_window=False,
        )
        assert ok is False

    def test_allowed_after_cooldown_expires(self) -> None:
        now = 1_000_000.0
        connector = self._connector(duration_s=IBC_HARDKILL_AFTER_S + 60)
        ok = _should_attempt_hard_kill(
            connector=connector,
            now_ts=now,
            last_hardkill_ts=now - (IBC_HARDKILL_COOLDOWN_S + 1),
            soft_restart_failures=2,
            in_reset_window=False,
        )
        assert ok is True
