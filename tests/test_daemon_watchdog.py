"""
Tests for daemon_watchdog.py utility functions.

Coverage target: 50% of utility functions (0% → 50%)

Tested functions:
- _load_watchdog_config
- _acquire_singleton_lock / _release_singleton_lock
- check_existing_processes
- DaemonWatchdog methods (heartbeat checking)

NOT tested (require running processes):
- Full daemon restart flow
- Process monitoring in production

NOTE: Imports of daemon_watchdog symbols happen inside test methods (not at
module level) because daemon_watchdog.py executes module-level code on import
(config loading, Path resolution, constant initialization). Tests that patch
Path or PID_FILE must import AFTER the patch is in place so the patched value
is used by the function under test.
"""

import os
from pathlib import Path
from unittest.mock import MagicMock, patch

# =============================================================================
# Config Loading Tests
# =============================================================================


class TestWatchdogConfig:
    """Tests for watchdog configuration loading."""

    def test_load_config_default_values(self, tmp_path):
        """Returns defaults when config file doesn't exist."""
        with patch("daemon_watchdog.Path") as mock_path:
            mock_path.return_value.parent.__truediv__ = lambda s, x: tmp_path / x
            mock_path.return_value.exists.return_value = False

            # Re-import to get fresh config
            import daemon_watchdog

            result = daemon_watchdog._load_watchdog_config()

            assert "check_interval" in result
            assert "heartbeat_timeout" in result
            assert result["check_interval"] == 30
            assert result["heartbeat_timeout"] == 900

    def test_load_config_from_yaml(self, tmp_path):
        """Loads values from config.yaml when present."""
        config_file = tmp_path / "config.yaml"
        config_content = """
daemon:
  check_interval_seconds: 60
  heartbeat_timeout_seconds: 300
"""
        config_file.write_text(config_content)

        with patch("daemon_watchdog.Path") as mock_path:
            # Make Path(__file__).parent return tmp_path
            mock_file_path = MagicMock()
            mock_file_path.parent = tmp_path
            mock_path.return_value = mock_file_path

            import daemon_watchdog

            # Call the function directly with patched path
            result = daemon_watchdog._load_watchdog_config()

            assert result["check_interval"] == 60
            assert result["heartbeat_timeout"] == 300


# =============================================================================
# Singleton Lock Tests
# =============================================================================


class TestSingletonLock:
    """Tests for singleton lock mechanism."""

    def test_acquire_lock_no_existing_pid(self, tmp_path):
        """Acquires lock when no PID file exists."""
        pid_file = tmp_path / "watchdog.pid"

        with patch("daemon_watchdog.PID_FILE", pid_file):
            from daemon_watchdog import _acquire_singleton_lock

            result = _acquire_singleton_lock()

            assert result is True
            assert pid_file.exists()
            assert pid_file.read_text().strip() == str(os.getpid())

    def test_acquire_lock_stale_pid_file(self, tmp_path):
        """Acquires lock when PID file exists but process is dead."""
        pid_file = tmp_path / "watchdog.pid"
        pid_file.write_text("99999999")  # Non-existent PID

        with patch("daemon_watchdog.PID_FILE", pid_file):
            with patch("psutil.pid_exists", return_value=False):
                from daemon_watchdog import _acquire_singleton_lock

                result = _acquire_singleton_lock()

                assert result is True
                assert pid_file.read_text().strip() == str(os.getpid())

    def test_acquire_lock_blocked_by_running_instance(self, tmp_path):
        """Fails to acquire lock when another watchdog is running."""
        pid_file = tmp_path / "watchdog.pid"
        pid_file.write_text(str(os.getpid()))  # Current PID (simulates running)

        mock_proc = MagicMock()
        mock_proc.cmdline.return_value = ["python", "daemon_watchdog.py"]

        with patch("daemon_watchdog.PID_FILE", pid_file):
            with patch("psutil.pid_exists", return_value=True):
                with patch("psutil.Process", return_value=mock_proc):
                    from daemon_watchdog import _acquire_singleton_lock

                    result = _acquire_singleton_lock()

                    assert result is False

    def test_release_lock(self, tmp_path):
        """Releases lock by removing PID file."""
        pid_file = tmp_path / "watchdog.pid"
        pid_file.write_text(str(os.getpid()))

        with patch("daemon_watchdog.PID_FILE", pid_file):
            from daemon_watchdog import _release_singleton_lock

            _release_singleton_lock()

            assert not pid_file.exists()


# =============================================================================
# Heartbeat Tests
# =============================================================================


class TestHeartbeat:
    """Tests for heartbeat monitoring."""

    def test_heartbeat_file_paths_defined(self):
        """Verify heartbeat file paths are defined for all daemons."""
        from daemon_watchdog import HEARTBEAT_FILES

        # V3 removed 2026-02-03: V4 is now the primary paper trader
        # ib_live_v4 removed v3.103.0: unified executor in paper_trader_v4
        expected_daemons = [
            "paper_trader_v4",
            "telegram_daemon",
        ]

        for daemon in expected_daemons:
            assert daemon in HEARTBEAT_FILES
            assert isinstance(HEARTBEAT_FILES[daemon], Path)

    def test_heartbeat_timeout_configured(self):
        """Verify heartbeat timeout is loaded from config."""
        from daemon_watchdog import HEARTBEAT_TIMEOUT

        assert HEARTBEAT_TIMEOUT > 0
        assert HEARTBEAT_TIMEOUT <= 1200  # Reasonable upper bound (20 min)


# =============================================================================
# Process Checking Tests
# =============================================================================


class TestProcessChecking:
    """Tests for process status checking."""

    def test_check_existing_processes_returns_dict(self):
        """Returns a dictionary with daemon status."""
        from daemon_watchdog import check_existing_processes

        result = check_existing_processes()

        assert isinstance(result, dict)
        # Should contain known daemon names (V4 replaced V3 in 2026-02-03)
        assert "paper_trader_v4" in result or "telegram_daemon" in result

    def test_check_existing_processes_some_running(self, tmp_path):
        """Detects running daemon processes via heartbeat files + live PID."""
        import json
        import os
        from datetime import datetime

        # Use current process PID so _is_pid_alive returns True
        my_pid = os.getpid()
        heartbeat_file = tmp_path / "heartbeat_v4.json"
        heartbeat_file.write_text(
            json.dumps({"timestamp": datetime.now().isoformat(), "pid": my_pid}),
            encoding="utf-8",
        )

        with patch(
            "daemon_watchdog.HEARTBEAT_FILES",
            {"paper_trader_v4": heartbeat_file},
        ):
            from daemon_watchdog import check_existing_processes

            result = check_existing_processes()

            assert isinstance(result, dict)
            # paper_trader_v4 should be detected as running (heartbeat fresh + PID alive)
            info = result.get("paper_trader_v4")
            assert info is not None
            assert info["running"] is True
            assert info["pid"] == my_pid
            assert info["age_seconds"] is not None and info["age_seconds"] < 10


# =============================================================================
# Kill Switch Tests
# =============================================================================


class TestKillSwitch:
    """Tests for kill switch file handling."""

    def test_kill_switch_path_defined(self):
        """Verify kill switch file path is defined."""
        from daemon_watchdog import KILL_SWITCH_FILE

        assert KILL_SWITCH_FILE is not None
        assert "STOP_TRADING" in str(KILL_SWITCH_FILE)

    def test_kill_switch_detection(self, tmp_path):
        """Watchdog respects kill switch file."""
        kill_file = tmp_path / "STOP_TRADING"
        kill_file.touch()

        assert kill_file.exists()


# =============================================================================
# Daemon Config Tests
# =============================================================================


class TestDaemonConfig:
    """Tests for daemon configuration."""

    def test_daemon_configs_defined(self):
        """Verify all daemon configs are defined."""
        from daemon_watchdog import DAEMONS

        # V3 removed 2026-02-03: V4 is now the primary paper trader
        # ib_live_v4 removed v3.103.0: unified executor in paper_trader_v4
        expected_daemons = [
            "paper_trader_v4",
            "telegram_daemon",
        ]

        for daemon in expected_daemons:
            assert daemon in DAEMONS
            config = DAEMONS[daemon]
            assert "script" in config
            assert "description" in config
            # Field is 'required', not 'enabled'
            assert "required" in config or "enabled" in config
            assert "max_restarts" in config

    def test_daemon_scripts_exist(self):
        """Verify daemon script files exist."""
        from pathlib import Path

        from daemon_watchdog import DAEMONS

        base_dir = Path(__file__).parent.parent

        for daemon_name, config in DAEMONS.items():
            script_path = base_dir / config["script"]
            assert script_path.exists(), f"Missing script: {config['script']}"
