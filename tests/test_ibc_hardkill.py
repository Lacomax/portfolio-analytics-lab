"""Tests for ``src.utils.ibc_hardkill`` — psutil-based TWS hard-kill fallback.

Last-resort recovery for the case where IBC's CommandServer ``RESTART``
command times out or returns ``ERROR RESTART already in progress`` —
the empirical signature of IBC being wedged on a Java AWT modal dialog
(typically the "Unrecognized Username or Password" dialog from
IbcAlpha/IBC issue #345).

When ``RESTART`` cannot un-stick IBC, the only thing that does is killing
the JVM process at the OS level and re-launching from scratch. This
module wraps three primitives:

1. ``find_ibc_processes()`` — list pid + name + cmdline of TWS/IBC
   JVM processes the bot is allowed to kill.
2. ``kill_ibc_processes()`` — terminate then kill the matched processes.
3. ``relaunch_ibc()`` — fire-and-forget ``StartTWS.bat`` so a fresh IBC
   comes up.

Plus the orchestration helper ``hard_kill_and_relaunch()`` that does
all three with logging.

The module is pure I/O wrapper: every dependency (``psutil``,
``subprocess``) is dispatched through small functions so tests can mock
the boundary cleanly.
"""

from __future__ import annotations

from unittest.mock import MagicMock, patch


class TestFindIbcProcesses:
    """Tests for ``find_ibc_processes`` — predicate-driven process discovery."""

    def _proc(self, pid: int, name: str, cmdline: list[str] | None = None) -> MagicMock:
        proc = MagicMock()
        proc.info = {"pid": pid, "name": name, "cmdline": cmdline or []}
        proc.pid = pid
        return proc

    def test_matches_tws_exe_with_jts_in_cmdline(self):
        """Plain ``tws.exe`` with ``C:\\Jts`` in the command line is matched."""
        from src.utils.ibc_hardkill import find_ibc_processes

        procs = [
            self._proc(100, "tws.exe", [r"C:\Jts\1037\tws.exe"]),
            self._proc(200, "explorer.exe", [r"C:\Windows\explorer.exe"]),
        ]
        with patch("psutil.process_iter", return_value=procs):
            found = find_ibc_processes()
        assert [p.pid for p in found] == [100]

    def test_matches_javaw_with_ibc_in_cmdline(self):
        """``javaw.exe`` with ``IBC.jar`` in the command line is matched."""
        from src.utils.ibc_hardkill import find_ibc_processes

        procs = [
            self._proc(
                300,
                "javaw.exe",
                [
                    r"c:\users\x\appdata\local\programs\common\i4j_jres\zulu\bin\java.exe",
                    "-cp",
                    r"C:\Jts\1037\jars\twslaunch-1037.jar;C:\IBC\IBC.jar",
                    "ibcalpha.ibc.IbcTws",
                ],
            ),
            self._proc(400, "javaw.exe", [r"C:\Other\java.exe"]),
        ]
        with patch("psutil.process_iter", return_value=procs):
            found = find_ibc_processes()
        assert [p.pid for p in found] == [300]

    def test_matches_java_exe_too(self):
        """The console-mode ``java.exe`` should also match (rare, but possible)."""
        from src.utils.ibc_hardkill import find_ibc_processes

        procs = [
            self._proc(500, "java.exe", [r"java.exe", "-cp", r"C:\IBC\IBC.jar"]),
        ]
        with patch("psutil.process_iter", return_value=procs):
            found = find_ibc_processes()
        assert [p.pid for p in found] == [500]

    def test_skips_unrelated_jvm_processes(self):
        """Other JVMs must NOT be killed — only IBC/TWS-tagged ones."""
        from src.utils.ibc_hardkill import find_ibc_processes

        procs = [
            self._proc(600, "javaw.exe", [r"C:\elasticsearch\bin\java.exe"]),
            self._proc(700, "java.exe", [r"C:\maven\java.exe", "-cp", "spring-boot.jar"]),
        ]
        with patch("psutil.process_iter", return_value=procs):
            found = find_ibc_processes()
        assert found == []

    def test_handles_psutil_access_denied(self):
        """Some processes (e.g. system services) raise NoSuchProcess /
        AccessDenied during info lookup. Those must be skipped, not propagated."""
        import psutil

        from src.utils.ibc_hardkill import find_ibc_processes

        good = self._proc(800, "tws.exe", [r"C:\Jts\1037\tws.exe"])
        # process_iter swallows raises during attr-lookup itself; here we
        # simulate one item raising on iteration to confirm we don't blow up.
        bad = MagicMock()
        bad.info = {"pid": 999, "name": None}
        bad.pid = 999
        # Force info access to raise on the bad mock.
        type(bad).info = property(  # type: ignore[misc]
            lambda self: (_ for _ in ()).throw(psutil.AccessDenied(pid=999, name="protected"))
        )
        with patch("psutil.process_iter", return_value=[bad, good]):
            found = find_ibc_processes()
        assert [p.pid for p in found] == [800]


class TestKillIbcProcesses:
    """Tests for ``kill_ibc_processes`` — terminate-then-kill semantics."""

    def _proc(self, pid: int) -> MagicMock:
        proc = MagicMock()
        proc.pid = pid
        return proc

    def test_terminates_then_waits_then_returns_count(self):
        """Each matched process is terminated, then waited on briefly."""
        from src.utils.ibc_hardkill import kill_ibc_processes

        p1 = self._proc(101)
        p2 = self._proc(102)
        with patch("src.utils.ibc_hardkill.find_ibc_processes", return_value=[p1, p2]):
            killed = kill_ibc_processes(timeout=2.0)
        assert killed == 2
        p1.terminate.assert_called_once()
        p2.terminate.assert_called_once()
        p1.wait.assert_called_once_with(timeout=2.0)
        p2.wait.assert_called_once_with(timeout=2.0)

    def test_falls_back_to_kill_after_terminate_timeout(self):
        """If ``wait`` raises TimeoutExpired, escalate to ``kill()``."""
        import psutil

        from src.utils.ibc_hardkill import kill_ibc_processes

        p = self._proc(200)
        p.wait.side_effect = [psutil.TimeoutExpired(seconds=2.0), None]
        with patch("src.utils.ibc_hardkill.find_ibc_processes", return_value=[p]):
            killed = kill_ibc_processes(timeout=2.0)
        assert killed == 1
        p.terminate.assert_called_once()
        p.kill.assert_called_once()

    def test_zero_count_when_no_processes(self):
        """If nothing matches, return 0 — no error."""
        from src.utils.ibc_hardkill import kill_ibc_processes

        with patch("src.utils.ibc_hardkill.find_ibc_processes", return_value=[]):
            killed = kill_ibc_processes()
        assert killed == 0

    def test_continues_on_per_process_exception(self):
        """A single Process.terminate() failure must not stop killing the rest."""
        import psutil

        from src.utils.ibc_hardkill import kill_ibc_processes

        p1 = self._proc(301)
        p1.terminate.side_effect = psutil.NoSuchProcess(pid=301)
        p2 = self._proc(302)
        with patch("src.utils.ibc_hardkill.find_ibc_processes", return_value=[p1, p2]):
            killed = kill_ibc_processes()
        # p1 raised → not counted; p2 succeeded → counted.
        assert killed == 1
        p2.terminate.assert_called_once()


class TestRelaunchIbc:
    """Tests for ``relaunch_ibc`` — fire-and-forget StartTWS.bat."""

    def test_calls_subprocess_popen_on_start_tws_bat(self):
        from src.utils.ibc_hardkill import relaunch_ibc

        with patch("subprocess.Popen") as mock_popen:
            ok = relaunch_ibc()
        assert ok is True
        called_args = mock_popen.call_args[0][0]
        # First positional arg is the command list.
        assert any("StartTWS.bat" in part for part in called_args)

    def test_returns_false_on_subprocess_failure(self):
        """If the launcher binary cannot be spawned, return False, do not raise."""
        from src.utils.ibc_hardkill import relaunch_ibc

        with patch("subprocess.Popen", side_effect=FileNotFoundError("bat missing")):
            ok = relaunch_ibc()
        assert ok is False

    def test_does_not_block_on_relaunch(self):
        """Popen must NOT call .wait() or .communicate() — TWS startup is
        ~30-60 s and the supervisor runs inside the main loop."""
        from src.utils.ibc_hardkill import relaunch_ibc

        mock_proc = MagicMock()
        with patch("subprocess.Popen", return_value=mock_proc) as mock_popen:
            relaunch_ibc()
        mock_proc.wait.assert_not_called()
        mock_proc.communicate.assert_not_called()
        # Sanity: Popen was called exactly once.
        assert mock_popen.call_count == 1

    def test_uses_devnull_handles_to_protect_inner_for_loop(self):
        """All three std handles MUST be DEVNULL and close_fds MUST be True.

        Regression guard for incident 2026-05-09: inheriting parent
        handles broke ``for /f`` parsing of ``java.exe -XshowSettings``
        inside ``StartIBC.bat``, leaving ``%java_version%`` empty and
        a downstream ``set`` statement raising a German batch syntax
        error. The relaunched IBC died before TWS started.
        """
        import subprocess

        from src.utils.ibc_hardkill import relaunch_ibc

        with patch("subprocess.Popen") as mock_popen:
            relaunch_ibc()
        kwargs = mock_popen.call_args.kwargs
        assert kwargs.get("stdin") is subprocess.DEVNULL
        assert kwargs.get("stdout") is subprocess.DEVNULL
        assert kwargs.get("stderr") is subprocess.DEVNULL
        assert kwargs.get("close_fds") is True

    def test_strips_no_default_cwd_search_env_var(self):
        """``NoDefaultCurrentDirectoryInExePath`` MUST be removed from env.

        Real root cause of the 2026-05-09 incident. With the var set,
        cmd.exe inside StartIBC.bat does NOT search CWD for ``java.exe``
        after ``pushd %JAVA_PATH%`` and the JVM-version capture returns
        errorlevel 9009. The bat continues with ``%java_version%`` empty
        and the next ``set`` statement breaks. Without this env strip,
        the DEVNULL fix above is insufficient on its own.

        The strip must be case-insensitive: ``os.environ.copy()`` on
        Windows returns the variable under its uppercase name
        (``NODEFAULTCURRENTDIRECTORYINEXEPATH``), even though
        ``os.environ`` itself behaves case-insensitively.
        """
        from src.utils.ibc_hardkill import relaunch_ibc

        # Inject under the uppercase form Windows actually stores —
        # this is what tripped the first attempt at the fix.
        with (
            patch.dict(
                "os.environ",
                {"NODEFAULTCURRENTDIRECTORYINEXEPATH": "1"},
                clear=False,
            ),
            patch("subprocess.Popen") as mock_popen,
        ):
            relaunch_ibc()
        env_arg = mock_popen.call_args.kwargs.get("env")
        assert env_arg is not None, "env= must be passed explicitly to Popen"
        # Defensive: assert NEITHER casing leaks through.
        for key in env_arg:
            assert key.upper() != "NODEFAULTCURRENTDIRECTORYINEXEPATH", (
                f"env must NOT contain {key!r} (any casing) — "
                "see incident 2026-05-09 + module docstring"
            )


class TestHardKillAndRelaunch:
    """Tests for the orchestration helper ``hard_kill_and_relaunch``."""

    def test_kills_then_relaunches(self):
        """Kill and relaunch are dispatched in order."""
        from src.utils.ibc_hardkill import hard_kill_and_relaunch

        order: list[str] = []
        with (
            patch(
                "src.utils.ibc_hardkill.kill_ibc_processes",
                side_effect=lambda timeout=5.0: order.append("kill") or 2,
            ),
            patch(
                "src.utils.ibc_hardkill.relaunch_ibc",
                side_effect=lambda: order.append("launch") or True,
            ),
        ):
            ok, killed, msg = hard_kill_and_relaunch()
        assert ok is True
        assert killed == 2
        assert order == ["kill", "launch"]
        assert "killed=2" in msg.lower() or "2 process" in msg.lower()

    def test_returns_failure_when_relaunch_fails(self):
        """Even if killed > 0, if relaunch fails the overall result is False."""
        from src.utils.ibc_hardkill import hard_kill_and_relaunch

        with (
            patch("src.utils.ibc_hardkill.kill_ibc_processes", return_value=3),
            patch("src.utils.ibc_hardkill.relaunch_ibc", return_value=False),
        ):
            ok, killed, msg = hard_kill_and_relaunch()
        assert ok is False
        assert killed == 3

    def test_returns_failure_when_zero_killed(self):
        """If no IBC process was found, there is nothing to recover —
        re-launching alone is unsafe (could collide with a healthy IBC)."""
        from src.utils.ibc_hardkill import hard_kill_and_relaunch

        with (
            patch("src.utils.ibc_hardkill.kill_ibc_processes", return_value=0),
            patch("src.utils.ibc_hardkill.relaunch_ibc") as mock_launch,
        ):
            ok, killed, msg = hard_kill_and_relaunch()
        assert ok is False
        assert killed == 0
        mock_launch.assert_not_called()
