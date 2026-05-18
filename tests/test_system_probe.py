"""Unit tests for ``src.utils.system_probe``.

The probe is read-only and bounded-latency, so the only failure modes
are (a) external API misuse (psutil throws AccessDenied, socket raises
OSError) and (b) misclassification of the probe result. Both are
covered here with mock injection so the tests don't depend on the
host having TWS running.
"""

from __future__ import annotations

import socket
from unittest.mock import MagicMock, patch

import pytest

from src.utils import system_probe

# ---------------------------------------------------------------------------
# get_tws_pid / _find_tws_pids
# ---------------------------------------------------------------------------


def _mk_proc(pid: int, name: str, cmdline: list[str] | None = None) -> MagicMock:
    """Create a fake psutil.Process compatible enough for the probe."""
    proc = MagicMock()
    proc.info = {"pid": pid, "name": name, "cmdline": cmdline or []}
    return proc


def test_get_tws_pid_returns_lowest_pid_when_multiple():
    procs = [
        _mk_proc(5000, "tws.exe"),
        _mk_proc(1234, "tws1.exe"),
        _mk_proc(9999, "javaw.exe", cmdline=["java", "-cp", "Jts/1037/jars/...", "IBC.jar"]),
    ]
    with patch.object(system_probe.psutil, "process_iter", return_value=procs):
        assert system_probe.get_tws_pid() == 1234


def test_get_tws_pid_returns_none_when_no_match():
    procs = [
        _mk_proc(1, "explorer.exe"),
        _mk_proc(2, "chrome.exe"),
    ]
    with patch.object(system_probe.psutil, "process_iter", return_value=procs):
        assert system_probe.get_tws_pid() is None


def test_get_tws_pid_ignores_jvm_without_ownership_marker():
    # Random JVM (e.g. Elasticsearch) must NOT be matched.
    procs = [
        _mk_proc(7777, "javaw.exe", cmdline=["java", "-jar", "elastic.jar"]),
    ]
    with patch.object(system_probe.psutil, "process_iter", return_value=procs):
        assert system_probe.get_tws_pid() is None


def test_get_tws_pid_matches_jvm_with_jts_marker():
    procs = [
        _mk_proc(8888, "java.exe", cmdline=["java", "-cp", "Jts/jars/...", "Main"]),
    ]
    with patch.object(system_probe.psutil, "process_iter", return_value=procs):
        assert system_probe.get_tws_pid() == 8888


def test_find_pids_survives_psutil_exceptions():
    # Each exception type from psutil must be swallowed and skip the proc.
    bad_proc = MagicMock()
    # The `.info` attribute itself raises — simulates AccessDenied at lookup.
    type(bad_proc).info = property(
        lambda self: (_ for _ in ()).throw(system_probe.psutil.AccessDenied(pid=999))
    )
    good_proc = _mk_proc(1000, "tws.exe")
    with patch.object(system_probe.psutil, "process_iter", return_value=[bad_proc, good_proc]):
        assert system_probe._find_tws_pids() == [1000]


# ---------------------------------------------------------------------------
# is_port_open
# ---------------------------------------------------------------------------


def test_is_port_open_returns_true_when_connect_succeeds():
    fake_sock = MagicMock()
    fake_sock.connect_ex.return_value = 0
    with patch("socket.socket", return_value=fake_sock):
        assert system_probe.is_port_open("127.0.0.1", 7497) is True
    fake_sock.close.assert_called_once()


def test_is_port_open_returns_false_when_connect_refused():
    fake_sock = MagicMock()
    fake_sock.connect_ex.return_value = 10061  # WSAECONNREFUSED on Windows
    with patch("socket.socket", return_value=fake_sock):
        assert system_probe.is_port_open("127.0.0.1", 7497) is False


def test_is_port_open_returns_none_on_socket_error():
    with patch("socket.socket", side_effect=OSError("socket creation failed")):
        assert system_probe.is_port_open("127.0.0.1", 7497) is None


def test_is_port_open_returns_none_on_gaierror():
    fake_sock = MagicMock()
    fake_sock.connect_ex.side_effect = socket.gaierror("DNS")
    with patch("socket.socket", return_value=fake_sock):
        assert system_probe.is_port_open("bogus.host", 7497) is None


# ---------------------------------------------------------------------------
# probe_summary / categorize_failure
# ---------------------------------------------------------------------------


def test_probe_summary_renders_human_readable():
    fake_pid = 10188
    with (
        patch.object(system_probe, "_find_tws_pids", return_value=[fake_pid]),
        patch.object(system_probe, "is_port_open", side_effect=[True, True]),
    ):
        summary = system_probe.probe_summary("127.0.0.1", 7497)
        assert "tws_pid=10188" in summary
        assert "port_7497=open" in summary
        assert "net=ok" in summary


def test_probe_summary_reports_no_tws():
    with (
        patch.object(system_probe, "_find_tws_pids", return_value=[]),
        patch.object(system_probe, "is_port_open", side_effect=[False, True]),
    ):
        summary = system_probe.probe_summary("127.0.0.1", 7497)
        assert "tws_pid=None" in summary
        assert "port_7497=closed" in summary


def test_probe_summary_marks_unknown_when_probe_fails():
    with (
        patch.object(system_probe, "_find_tws_pids", return_value=[]),
        patch.object(system_probe, "is_port_open", side_effect=[None, None]),
    ):
        summary = system_probe.probe_summary()
        assert "port_7497=?" in summary
        assert "net=?" in summary


@pytest.mark.parametrize(
    ("tws_pid", "port", "net", "expected"),
    [
        ([1], True, True, "OK"),
        ([], False, True, "PROCESS_CRASH"),
        ([1], False, True, "API_NOT_READY"),
        ([1], True, False, "UPLINK_LOSS"),
        ([], None, None, "PROCESS_CRASH"),  # crash dominates regardless
        ([1], None, True, "UNKNOWN"),  # port indeterminate
    ],
)
def test_categorize_failure_classifies_correctly(
    tws_pid: list[int], port: bool | None, net: bool | None, expected: str
) -> None:
    with (
        patch.object(system_probe, "_find_tws_pids", return_value=tws_pid),
        patch.object(system_probe, "is_port_open", side_effect=[port, net]),
    ):
        assert system_probe.categorize_failure() == expected
