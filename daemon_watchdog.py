#!/usr/bin/env python3
"""
Daemon Watchdog - Auto-restart for Trading Daemons
===================================================
Monitors and automatically restarts crashed daemons.

Daemons monitored:
- paper_trader_v4.py: Paper trading (V4 - 5 portfolios: CON/HYB/SMART/CARVER/MAX, uses src/core)
- telegram_daemon.py: Telegram bot
- scripts/serve_dashboard.py: Live HTML dashboard (port 8050, F5 refresh)

Usage:
    python daemon_watchdog.py              # Run watchdog
    python daemon_watchdog.py --status     # Check daemon status
    python daemon_watchdog.py --stop-all   # Stop all daemons
    python daemon_watchdog.py --restart <name>  # Restart specific daemon
    python daemon_watchdog.py --restart-all     # Restart all daemons
    python daemon_watchdog.py --reset-portfolios  # Reset V4 paper portfolios to $10K
"""

from __future__ import annotations

import argparse
import json
import logging
import os
import platform
import signal
import subprocess
import sys
import time
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from src.utils.file_io import safe_read_json, safe_write_json

# Configure logging
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [WATCHDOG] %(message)s",
    datefmt="%Y-%m-%d %H:%M:%S",
)
logger = logging.getLogger(__name__)

# Daemon configurations
DAEMONS: dict[str, dict[str, Any]] = {
    "paper_trader_v4": {
        "script": "paper_trader_v4.py",
        "description": "Paper Trader V4 (src/core)",
        "required": True,  # PRIMARY 2026-02-03: V4 uses src/core for backtest parity
        "restart_delay": 10,
        "max_restarts": 5,
    },
    "telegram_daemon": {
        "script": "telegram_daemon.py",
        "description": "Telegram Bot",
        "required": True,
        "restart_delay": 15,  # longer delay for Telegram API
        "max_restarts": 3,
    },
    "dashboard": {
        "script": "scripts/serve_dashboard.py",
        "args": ["--no-browser"],
        "description": "Live HTML Dashboard (port 8050)",
        "required": False,  # Non-critical — doesn't affect trading
        "restart_delay": 5,
        "max_restarts": 10,  # Lightweight — restart freely
    },
}


# H2 FIX: Load watchdog config from config.yaml
def _load_watchdog_config():
    """Load watchdog configuration from config.yaml."""
    config_file = Path(__file__).parent / "config.yaml"
    if config_file.exists():
        try:
            import yaml

            with config_file.open(encoding="utf-8") as f:
                config = yaml.safe_load(f)
            daemon_cfg = config.get("daemon", {})
            return {
                "check_interval": daemon_cfg.get("check_interval_seconds", 30),
                "heartbeat_timeout": daemon_cfg.get("heartbeat_timeout_seconds", 900),
            }
        except Exception as e:
            logger.warning("Config load failed, using watchdog defaults: %s", e)
    return {"check_interval": 30, "heartbeat_timeout": 900}


_watchdog_cfg = _load_watchdog_config()

# Watchdog check interval (seconds)
CHECK_INTERVAL = _watchdog_cfg["check_interval"]

# Heartbeat monitoring
HEARTBEAT_TIMEOUT = _watchdog_cfg["heartbeat_timeout"]  # From config.yaml, default 2 minutes

# Daemon name -> heartbeat producer (for src.utils.heartbeats). Paths are
# derived at call time via heartbeat_path() so they track the StateStore root.
_HEARTBEAT_PRODUCERS = {
    "paper_trader_v4": "paper_v4",
    "telegram_daemon": "telegram",
    "dashboard": "dashboard",
}


def _heartbeat_path_for(daemon: str) -> Path | None:
    """Resolve the StateStore-backed heartbeat file path for ``daemon``."""
    producer = _HEARTBEAT_PRODUCERS.get(daemon)
    if producer is None:
        return None
    from src.utils.heartbeats import heartbeat_path

    return heartbeat_path(producer)


class _HeartbeatFiles:
    """Dict-like view over StateStore-backed heartbeat paths (back-compat shim)."""

    def __contains__(self, daemon: str) -> bool:
        return daemon in _HEARTBEAT_PRODUCERS

    def get(self, daemon: str, default: Path | None = None) -> Path | None:
        path = _heartbeat_path_for(daemon)
        return path if path is not None else default

    def __getitem__(self, daemon: str) -> Path:
        path = _heartbeat_path_for(daemon)
        if path is None:
            raise KeyError(daemon)
        return path

    def items(self) -> list[tuple[str, Path]]:
        return [(d, p) for d in _HEARTBEAT_PRODUCERS if (p := _heartbeat_path_for(d)) is not None]


HEARTBEAT_FILES = _HeartbeatFiles()

# Kill switch file
KILL_SWITCH_FILE = Path(__file__).parent / "STOP_TRADING"

# C1 FIX: PID file for singleton instance (prevents multiple watchdogs)
PID_FILE = Path(__file__).parent / "data" / "watchdog.pid"


def _acquire_singleton_lock() -> bool:
    """
    Acquire singleton lock using FileLock + PID file.

    Returns True if lock acquired (we're the only instance).
    Returns False if another instance is running.
    """
    pid_dir = PID_FILE.parent
    pid_dir.mkdir(exist_ok=True)

    try:
        import filelock as _fl

        lock = _fl.FileLock(str(PID_FILE) + ".lock", timeout=2)
    except ImportError:
        lock = None

    try:
        ctx = lock or __import__("contextlib").nullcontext()
        with ctx:
            if PID_FILE.exists():
                try:
                    with PID_FILE.open(encoding="utf-8") as f:
                        old_pid = int(f.read().strip())

                    # Check if that process is still running
                    import psutil

                    if psutil.pid_exists(old_pid):
                        # Check if it's actually our watchdog (not a recycled PID)
                        try:
                            proc = psutil.Process(old_pid)
                            cmdline = " ".join(proc.cmdline()).lower()
                            if "daemon_watchdog" in cmdline or "watchdog" in cmdline:
                                logger.error(
                                    f"Another watchdog instance is running (PID {old_pid})"
                                )
                                return False
                        except (psutil.NoSuchProcess, psutil.AccessDenied):
                            pass  # Process died or we can't access it, stale PID file

                    # Stale PID file, remove it
                    logger.info(f"Removing stale PID file (old PID {old_pid} not running)")
                except (ValueError, FileNotFoundError, PermissionError) as e:
                    logger.warning(f"Could not read PID file: {e}")

            # Write our PID
            with PID_FILE.open("w", encoding="utf-8") as f:
                f.write(str(os.getpid()))
            logger.debug(f"Acquired singleton lock (PID {os.getpid()})")
            return True
    except Exception as e:
        logger.error(f"Could not acquire singleton lock: {e}")
        return False


def _release_singleton_lock():
    """Release the singleton lock by removing PID file."""
    try:
        if PID_FILE.exists():
            PID_FILE.unlink()
            logger.debug("Released singleton lock")
    except Exception as e:
        logger.warning(f"Could not remove PID file: {e}")


def _parse_ciminstance_csv(stdout: str) -> list[tuple[int, str]]:
    """Parse CSV output from PowerShell Get-CimInstance ConvertTo-Csv.

    Expects CSV with header row: "ProcessId","CommandLine"

    Args:
        stdout: Raw stdout from PowerShell ConvertTo-Csv -NoTypeInformation

    Returns:
        List of (pid, cmdline) tuples parsed from the CSV output.
    """
    results: list[tuple[int, str]] = []
    lines = stdout.strip().split("\n")
    for raw_line in lines[1:]:  # Skip header row
        if not raw_line.strip():
            continue
        # CSV format: "ProcessId","CommandLine"
        # Parse carefully - CommandLine may contain quotes and commas
        line = raw_line.strip()
        if line.startswith('"'):
            # Find first field (ProcessId)
            first_quote_end = line.find('","')
            if first_quote_end == -1:
                continue
            pid_str = line[1:first_quote_end]
            cmdline = (
                line[first_quote_end + 3 : -1]
                if line.endswith('"')
                else line[first_quote_end + 3 :]
            )
        else:
            parts = line.split(",", 1)
            if len(parts) < 2:
                continue
            pid_str = parts[0].strip().strip('"')
            cmdline = parts[1].strip().strip('"')

        try:
            pid = int(pid_str)
        except ValueError:
            continue

        results.append((pid, cmdline))
    return results


# H5 FIX: Dynamic project directory name for process matching
# Instead of hardcoding "13_claude", derive from the actual project parent directory.
_PROJECT_DIR_NAME = Path(__file__).parent.name.lower()


class DaemonWatchdog:
    """Monitors and restarts trading daemons."""

    def __init__(self):
        self.base_path = Path(__file__).parent
        self.processes: dict[str, subprocess.Popen[Any] | None] = {}
        self.restart_counts: dict[str, list[datetime]] = {name: [] for name in DAEMONS}
        self.running = True
        self._shutdown_started = False  # Re-entrancy guard for signal handler
        self._last_backup_date: str | None = None

        # H1 FIX: Platform-specific signal handlers for graceful shutdown
        signal.signal(signal.SIGINT, self._signal_handler)
        if platform.system() == "Windows":
            # Windows: Use SIGBREAK (Ctrl+Break) instead of SIGTERM
            try:
                signal.signal(signal.SIGBREAK, self._signal_handler)
            except (AttributeError, ValueError):
                pass  # SIGBREAK not available
        else:
            # Unix: SIGTERM works correctly
            signal.signal(signal.SIGTERM, self._signal_handler)

    def _signal_handler(self, _signum, _frame):
        """Handle shutdown signals (once only — re-entrant safe)."""
        if self._shutdown_started:
            return  # Already shutting down, ignore repeated signals
        self._shutdown_started = True
        logger.info("Shutdown signal received, stopping all daemons...")
        self.running = False
        self.stop_all()

    def _is_process_running(self, name: str) -> bool:
        """Check if a daemon process is running."""
        if name not in self.processes:
            return False

        proc = self.processes[name]
        if proc is None:
            return False

        # Check if process is still running
        return proc.poll() is None

    def _can_restart(self, name: str) -> bool:
        """Check if we can restart (rate limiting)."""
        config = DAEMONS[name]
        max_restarts = config["max_restarts"]

        # Clean old restart records (older than 1 hour)
        now = datetime.now(tz=UTC)
        self.restart_counts[name] = [
            t for t in self.restart_counts[name] if (now - t).total_seconds() < 3600
        ]

        return len(self.restart_counts[name]) < int(max_restarts)

    def _kill_existing_instances(self, script_name: str) -> int:
        """Kill any existing instances of a script to prevent duplicates.

        Uses fast methods:
        - Windows: Get-CimInstance (faster than Get-WmiObject) + Stop-Process
        - Linux: pkill
        """
        killed = 0

        # H4 FIX: Validate script_name to prevent command injection
        if not script_name or not script_name.endswith(".py"):
            logger.warning(f"Invalid script name: {script_name}")
            return 0

        # Only allow alphanumeric, underscore, dash, path separators, and .py extension
        safe_name = "".join(c for c in script_name if c.isalnum() or c in "_-./\\")
        if safe_name != script_name:
            logger.warning(f"Script name contains invalid characters: {script_name}")
            return 0

        if platform.system() == "Windows":
            try:
                # Use Get-CimInstance (faster than Get-WmiObject, available since PS 3.0)
                # Filter by command line containing script name.
                # NOTE: The PowerShell subprocess itself contains script_name in
                # its CommandLine (as part of the WMI filter string), so we must
                # run it via Popen to get its PID and exclude it from results.
                # Use basename only — WQL backslash is an escape char, and
                # paths in CommandLine use OS-specific separators
                search_name = script_name.rsplit("/", 1)[-1].rsplit("\\", 1)[-1]
                ps_cmd = (
                    f"Get-CimInstance Win32_Process -Filter \"CommandLine like '%{search_name}%'\" | "
                    f"Where-Object {{ $_.ProcessId -ne {os.getpid()} }} | "
                    "Select-Object ProcessId, CommandLine"
                )
                ps_proc = subprocess.Popen(
                    ["powershell", "-NoProfile", "-Command", ps_cmd],
                    stdout=subprocess.PIPE,
                    stderr=subprocess.PIPE,
                    text=True,
                    encoding="utf-8",
                    errors="replace",
                )
                ps_helper_pid = ps_proc.pid
                stdout, _ = ps_proc.communicate(timeout=10)

                # Parse output: each line has PID and CommandLine
                pids_to_kill: list[str] = []
                lines = stdout.strip().split("\n")
                for line in lines:
                    parts = line.strip().split(None, 1)  # Split on first whitespace
                    if not parts or not parts[0].isdigit():
                        continue
                    pid_str = parts[0]
                    # Exclude the PowerShell helper subprocess (its CommandLine
                    # contains script_name as part of the WMI filter string)
                    if int(pid_str) == ps_helper_pid:
                        continue
                    pids_to_kill.append(pid_str)

                for pid in pids_to_kill:
                    try:
                        tk_result = subprocess.run(
                            ["taskkill", "/F", "/T", "/PID", pid],
                            capture_output=True,
                            timeout=3,
                            check=False,
                        )
                        # Only count as killed if taskkill succeeded (rc=0).
                        # Already-dead processes return non-zero.
                        if tk_result.returncode == 0:
                            logger.info(f"Killed existing instance of {script_name} (PID: {pid})")
                            killed += 1
                    except subprocess.TimeoutExpired:
                        logger.warning(f"Timeout killing PID {pid}")
                    except Exception as e:
                        logger.debug(f"Could not kill PID {pid}: {e}")
            except subprocess.TimeoutExpired:
                logger.warning(f"Timeout checking for existing instances of {script_name}")
            except Exception as e:
                logger.warning(f"Error checking for existing instances: {e}")
        else:
            try:
                pkill_result = subprocess.run(
                    ["pkill", "-f", script_name],
                    capture_output=True,
                    timeout=5,
                    check=False,
                )
                if pkill_result.returncode == 0:
                    killed += 1
            except subprocess.TimeoutExpired:
                logger.warning(f"Timeout killing {script_name}")
            except Exception as e:
                logger.debug(f"pkill failed for {script_name}: {e}")

        if killed > 0:
            time.sleep(1)  # Give processes time to die
        return killed

    def _kill_all_trading_processes(self) -> int:
        """Kill ALL Python processes related to trading scripts.

        Uses PowerShell Get-CimInstance for reliable process detection on Windows 11.
        Kills any python.exe with 'tradebot' or our script names in command line.

        Returns:
            Number of processes killed
        """
        killed = 0
        current_pid = os.getpid()
        script_patterns = [config["script"] for config in DAEMONS.values()]

        if platform.system() == "Windows":
            try:
                # Use PowerShell Get-CimInstance (works on Windows 11, WMIC is deprecated)
                ps_cmd = (
                    "Get-CimInstance Win32_Process -Filter \"Name='python.exe'\" | "
                    "Select-Object ProcessId, CommandLine | "
                    "ConvertTo-Csv -NoTypeInformation"
                )
                result = subprocess.run(
                    ["powershell", "-NoProfile", "-Command", ps_cmd],
                    capture_output=True,
                    text=True,
                    timeout=15,
                    check=False,
                )

                pids_to_kill = []
                for pid, cmdline in _parse_ciminstance_csv(result.stdout):
                    if pid == current_pid:
                        continue

                    cmdline_lower = cmdline.lower()

                    # Check if this is one of our trading processes
                    matched_script = None
                    for pattern in script_patterns:
                        if pattern.lower() in cmdline_lower:
                            matched_script = pattern
                            break
                    if not matched_script and "tradebot" in cmdline_lower:
                        matched_script = "tradebot"
                    if not matched_script and _PROJECT_DIR_NAME in cmdline_lower:
                        matched_script = "tradebot"

                    if matched_script:
                        pids_to_kill.append((pid, matched_script))

                # Kill found processes
                for pid, script in pids_to_kill:
                    try:
                        subprocess.run(
                            ["taskkill", "/F", "/T", "/PID", str(pid)],
                            capture_output=True,
                            timeout=5,
                            check=False,
                        )
                        logger.info(f"Killed {script} (PID {pid})")
                        killed += 1
                    except Exception as e:
                        logger.debug(f"Could not kill PID {pid}: {e}")

            except subprocess.TimeoutExpired:
                logger.warning("Timeout getting process list")
            except Exception as e:
                logger.warning(f"Error killing processes: {e}")
        else:
            # Unix: use pkill
            for pattern in script_patterns:
                try:
                    pkill_res = subprocess.run(
                        ["pkill", "-f", str(pattern)],
                        capture_output=True,
                        timeout=5,
                        check=False,
                    )
                    if pkill_res.returncode == 0:
                        killed += 1
                except Exception as e:
                    # P1 FIX: Log pkill failures
                    logger.debug(f"pkill failed for pattern {pattern}: {e}")
            try:
                subprocess.run(
                    ["pkill", "-f", "tradebot"],
                    capture_output=True,
                    timeout=5,
                    check=False,
                )
            except Exception as e:
                # P1 FIX: Log pkill failures
                logger.debug(f"pkill failed for 'tradebot': {e}")

        if killed > 0:
            logger.info(f"{killed} trading process(es) killed")
            time.sleep(2)

        return killed

    def _verify_all_stopped(self) -> bool:
        """Verify no trading processes are running.

        Uses PowerShell Get-CimInstance for reliable process detection on Windows 11.

        Returns:
            True if all stopped, False if some still running
        """
        current_pid = os.getpid()
        script_patterns = [config["script"] for config in DAEMONS.values()]

        if platform.system() == "Windows":
            try:
                # Use PowerShell Get-CimInstance (works on Windows 11, WMIC is deprecated)
                ps_cmd = (
                    "Get-CimInstance Win32_Process -Filter \"Name='python.exe'\" | "
                    "Select-Object ProcessId, CommandLine | "
                    "ConvertTo-Csv -NoTypeInformation"
                )
                result = subprocess.run(
                    ["powershell", "-NoProfile", "-Command", ps_cmd],
                    capture_output=True,
                    text=True,
                    timeout=10,
                    check=False,
                )

                for pid, cmdline in _parse_ciminstance_csv(result.stdout):
                    if pid == current_pid:
                        continue

                    cmdline_lower = cmdline.lower()

                    # Check if this is one of our trading processes
                    for pattern in script_patterns:
                        if pattern.lower() in cmdline_lower:
                            logger.debug(f"Found running: {pattern} (PID {pid})")
                            return False
                    if "tradebot" in cmdline_lower:
                        logger.debug(f"Found tradebot process (PID {pid})")
                        return False
                    if _PROJECT_DIR_NAME in cmdline_lower:
                        logger.debug(f"Found project process (PID {pid})")
                        return False

                return True
            except Exception as e:
                logger.warning(f"Error verifying processes: {e}")
                return True  # Assume stopped if we can't check
        else:
            for pattern in script_patterns:
                # F029: bound subprocess so a hung pgrep cannot deadlock the
                # watchdog's _verify_all_stopped loop. 5s matches the timeout
                # applied on lines 369, 407, 458 elsewhere in this file.
                pgrep_res = subprocess.run(
                    ["pgrep", "-f", str(pattern)],
                    capture_output=True,
                    check=False,
                    timeout=5,
                )
                if pgrep_res.returncode == 0:
                    return False
            return True

    def start_daemon(self, name: str, skip_kill: bool = False) -> bool:
        """Start a specific daemon.

        Args:
            name: Daemon name (key in DAEMONS dict).
            skip_kill: If True, skip killing existing instances first.
                       Used by --restart-all which already did a bulk kill.
        """
        if name not in DAEMONS:
            logger.error(f"Unknown daemon: {name}")
            return False

        config = DAEMONS[name]
        script_path = self.base_path / config["script"]

        if not script_path.exists():
            logger.error(f"Script not found: {script_path}")
            return False

        # Kill any existing instances first to prevent duplicates
        if not skip_kill:
            self._kill_existing_instances(config["script"])

        try:
            # Build command with optional args
            cmd = [sys.executable, str(script_path)]
            if "args" in config:
                cmd.extend(config["args"])

            # Start the process (stderr → log file for post-mortem debugging)
            log_dir = self.base_path / "logs"
            log_dir.mkdir(exist_ok=True)
            stderr_path = log_dir / f"{name}_stderr.log"

            # Rotate stderr log if it exceeds 10 MB
            if stderr_path.exists() and stderr_path.stat().st_size > 10 * 1024 * 1024:
                backup = stderr_path.with_suffix(".log.1")
                try:
                    if backup.exists():
                        backup.unlink()
                    stderr_path.rename(backup)
                except OSError:
                    pass  # Race or permission — proceed with append

            stderr_file = stderr_path.open("a", encoding="utf-8")
            try:
                proc = subprocess.Popen(
                    cmd,
                    cwd=str(self.base_path),
                    stdout=subprocess.DEVNULL,
                    stderr=stderr_file,
                    creationflags=subprocess.CREATE_NEW_PROCESS_GROUP if os.name == "nt" else 0,
                )
            except Exception:
                stderr_file.close()
                raise
            # Close our copy of the file descriptor — the child process
            # inherited it and holds its own reference.  Bug: leaked FDs.
            stderr_file.close()

            self.processes[name] = proc
            logger.info(f"Started {name} (PID: {proc.pid}) - {config['description']}")

            # Seed heartbeat file with new PID so --status shows correct info
            # before the daemon writes its own heartbeat (IB can take 1-2 min)
            heartbeat_file = HEARTBEAT_FILES.get(name)
            if heartbeat_file:
                try:
                    seed = {
                        "timestamp": datetime.now(tz=UTC).isoformat(),
                        "pid": proc.pid,
                        "status": "starting",
                    }
                    with heartbeat_file.open("w", encoding="utf-8") as hf:
                        json.dump(seed, hf, indent=2)
                except Exception as e:
                    logger.debug(f"Could not seed heartbeat for {name}: {e}")

            return True

        except Exception as e:
            logger.error(f"Failed to start {name}: {e}")
            return False

    def stop_daemon(self, name: str) -> bool:
        """Stop a specific daemon."""
        if name not in self.processes or self.processes[name] is None:
            return True

        proc = self.processes[name]
        assert proc is not None  # Narrowing for mypy (checked above)

        try:
            if proc.poll() is None:  # Still running
                proc.terminate()
                try:
                    proc.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    proc.kill()
                    proc.wait()
                logger.info(f"Stopped {name} (PID: {proc.pid})")

            self.processes[name] = None
            return True

        except Exception as e:
            logger.error(f"Failed to stop {name}: {e}")
            return False

    def restart_daemon(self, name: str) -> bool:
        """Restart a daemon with rate limiting."""
        if not self._can_restart(name):
            logger.warning(f"Rate limit reached for {name}, skipping restart")
            return False

        config = DAEMONS[name]

        logger.info(f"Restarting {name}...")
        self.stop_daemon(name)

        # Wait before restart
        time.sleep(config["restart_delay"])

        if self.start_daemon(name):
            self.restart_counts[name].append(datetime.now(tz=UTC))
            return True
        return False

    def start_all(self):
        """Start all daemons."""
        logger.info("Starting all daemons...")
        for name in DAEMONS:
            if not self._is_process_running(name):
                self.start_daemon(name)
                time.sleep(2)  # Stagger starts

    def stop_all(self):
        """Stop all daemons."""
        logger.info("Stopping all daemons...")
        for name in DAEMONS:
            self.stop_daemon(name)

    def _check_heartbeat(self, name: str) -> dict[str, Any] | None:
        """
        Check if daemon's heartbeat is recent.
        Returns heartbeat data if alive, None if stale/missing.

        Status-aware (LOW-A9): heartbeats with status 'connecting' or
        'reconnecting' get a 3x timeout to avoid false restarts during
        legitimate IB reconnection waits.
        """
        heartbeat_file = HEARTBEAT_FILES.get(name)
        if not heartbeat_file or not heartbeat_file.exists():
            return None

        data = safe_read_json(heartbeat_file)
        if not data:
            logger.debug(f"Could not read heartbeat for {name}")
            return None

        try:
            last_beat = datetime.fromisoformat(data["timestamp"])
            # Ensure tz-aware for comparison with datetime.now(tz=UTC)
            if last_beat.tzinfo is None:
                last_beat = last_beat.replace(tzinfo=UTC)
            age_seconds = (datetime.now(tz=UTC) - last_beat).total_seconds()

            # Status-aware timeout: allow longer for connecting/reconnecting
            status = data.get("status", "running")
            if status in ("connecting", "reconnecting", "waiting"):
                timeout = HEARTBEAT_TIMEOUT * 3  # 6 min for reconnect states
            else:
                timeout = HEARTBEAT_TIMEOUT

            if age_seconds > timeout:
                logger.warning(
                    f"{name} heartbeat stale ({age_seconds:.0f}s old, "
                    f"status={status}, timeout={timeout}s)"
                )
                return None

            data["age_seconds"] = age_seconds
            return dict(data)
        except Exception as e:
            logger.debug(f"Could not read heartbeat for {name}: {e}")
            return None

    def _is_kill_switch_active(self) -> bool:
        """Check if kill switch is active."""
        return KILL_SWITCH_FILE.exists()

    def check_and_restart(self):
        """Check all daemons and restart any that have stopped or are hung."""
        # Check kill switch first
        if self._is_kill_switch_active():
            logger.info("Kill switch active - skipping restart checks")
            return

        for name, config in DAEMONS.items():
            process_running = self._is_process_running(name)
            heartbeat = self._check_heartbeat(name)

            # Case 1: Process not running
            if not process_running:
                if config["required"]:
                    # Log exit code for post-mortem debugging
                    proc = self.processes.get(name)
                    exit_code = proc.returncode if proc is not None else "unknown"
                    logger.warning(f"{name} is not running! (exit code: {exit_code})")
                    self.restart_daemon(name)

            # Case 2: Process running but heartbeat stale (hung process)
            elif heartbeat is None and name in HEARTBEAT_FILES:
                logger.warning(f"{name} appears hung (no heartbeat)!")
                self.restart_daemon(name)

            # Case 3: Process running and heartbeat OK
            elif heartbeat:
                age = heartbeat.get("age_seconds", 0)
                status = heartbeat.get("status", "unknown")
                if age > 120:  # Log if heartbeat is getting old
                    logger.debug(f"{name}: heartbeat {age:.0f}s old, status={status}")

    def send_telegram_alert(self, message: str) -> bool:
        """
        Send alert via Telegram (F3 feature).

        Args:
            message: HTML-formatted alert message

        Returns:
            True if sent successfully, False otherwise
        """
        token = os.environ.get("TELEGRAM_BOT_TOKEN")
        chat_id = os.environ.get("TELEGRAM_CHAT_ID")

        if not token or not chat_id:
            logger.debug("Telegram credentials not configured")
            return False

        try:
            import requests

            url = f"https://api.telegram.org/bot{token}/sendMessage"
            response = requests.post(
                url,
                json={"chat_id": chat_id, "text": message, "parse_mode": "HTML"},
                timeout=10,
            )
            response.raise_for_status()
            return True
        except Exception as e:
            logger.warning(f"Failed to send Telegram alert: {e}")
            return False

    def check_daemon_health(self) -> bool:
        """
        Check if daemons are healthy and alert if not (F3 feature).

        Returns:
            True if all daemons are healthy, False if issues found
        """
        issues = []

        # Check heartbeat age for each daemon
        for name, heartbeat_file in HEARTBEAT_FILES.items():
            if not heartbeat_file.exists():
                issues.append(f"{name}: heartbeat file missing")
                continue

            data = safe_read_json(heartbeat_file)
            if data is None:
                issues.append(f"{name}: heartbeat file corrupto o ilegible")
                continue

            try:
                timestamp_str = data.get("timestamp")
                if not timestamp_str:
                    issues.append(f"{name}: timestamp missing")
                    continue

                ts = datetime.fromisoformat(timestamp_str)
                # Ensure tz-aware for comparison with datetime.now(tz=UTC)
                if ts.tzinfo is None:
                    ts = ts.replace(tzinfo=UTC)
                age_minutes = (datetime.now(tz=UTC) - ts).total_seconds() / 60

                if age_minutes > 10:
                    issues.append(f"{name} no responde (ultimo heartbeat: {age_minutes:.0f} min)")

                # Check status
                status = data.get("status", "unknown")
                if status == "stopped":
                    issues.append(f"{name} esta detenido")
                elif status == "paused":
                    issues.append(f"{name} esta pausado (kill switch?)")

            except Exception as e:
                issues.append(f"{name}: error leyendo heartbeat - {e}")

        # Check if processes are running
        for name, config in DAEMONS.items():
            if not self._is_process_running(name) and config["required"]:
                issues.append(f"{name}: proceso no esta corriendo")

        if issues:
            alert = "<b>ALERTA SISTEMA</b>\n\n"
            for issue in issues:
                alert += f"- {issue}\n"
            alert += f"\nTimestamp: {datetime.now(tz=UTC).strftime('%Y-%m-%d %H:%M:%S')}"
            self.send_telegram_alert(alert)
            logger.warning(f"Health check found {len(issues)} issues")
            return False

        return True

    def get_status(self) -> dict[str, dict[str, Any]]:
        """Get status of all daemons including heartbeat info."""
        status: dict[str, dict[str, Any]] = {}
        for name, config in DAEMONS.items():
            running = self._is_process_running(name)
            proc = self.processes.get(name)
            pid: int | None = proc.pid if proc and running else None

            restarts = len(self.restart_counts[name])
            heartbeat = self._check_heartbeat(name)

            status[name] = {
                "running": running,
                "pid": pid,
                "description": config["description"],
                "restarts_last_hour": restarts,
                "heartbeat": heartbeat,
                "healthy": running and (heartbeat is not None or name not in HEARTBEAT_FILES),
            }
        return status

    def print_status(self):
        """Print status table with heartbeat info."""
        status = self.get_status()

        print("\n" + "=" * 60)
        print("DAEMON STATUS")
        print("=" * 60)

        # Kill switch status
        if self._is_kill_switch_active():
            print("\n[KILL SWITCH ACTIVE] - Trading paused")

        for name, info in status.items():
            if info["healthy"]:
                status_str = "HEALTHY"
            elif info["running"]:
                status_str = "RUNNING (no heartbeat)"
            else:
                status_str = "STOPPED"

            pid_str = f"PID: {info['pid']}" if info["pid"] else "Not running"
            restarts = info["restarts_last_hour"]

            print(f"\n[{status_str}] {name}")
            print(f"     {info['description']}")
            print(f"     {pid_str}")

            # Heartbeat info
            hb = info.get("heartbeat")
            if hb:
                age = hb.get("age_seconds", 0)
                hb_status = hb.get("status", "unknown")
                print(f"     Heartbeat: {age:.0f}s ago ({hb_status})")
            elif name in HEARTBEAT_FILES:
                print("     Heartbeat: MISSING")

            if restarts > 0:
                print(f"     Restarts (last hour): {restarts}")

        print("\n" + "=" * 60)

    def _maybe_run_backup(self) -> None:
        """Run daily_backup once per day at or after 02:00 local time.

        The backup is skipped if it already ran today (tracked by
        ``_last_backup_date``).  Any exception is logged and swallowed so a
        backup failure never crashes the watchdog loop.
        """
        now = datetime.now()  # noqa: DTZ005 — intentional local time for backup window
        today = now.strftime("%Y-%m-%d")
        if self._last_backup_date == today:
            return
        if now.hour >= 2:
            try:
                from scripts.backup_trading_db import daily_backup

                daily_backup()
                self._last_backup_date = today
            except Exception as exc:
                logger.error("Backup failed: %s", exc, exc_info=True)

    def run(self):
        """Main watchdog loop with health checks (F3)."""
        logger.info("=" * 50)
        logger.info("DAEMON WATCHDOG STARTED")
        logger.info("=" * 50)
        logger.info(f"Monitoring {len(DAEMONS)} daemons")
        logger.info(f"Check interval: {CHECK_INTERVAL}s")
        logger.info("Health check interval: 300s (5 min)")
        logger.info("Press Ctrl+C to stop")
        logger.info("=" * 50)

        # Initial start
        self.start_all()

        # F3: Health check interval (every 5 minutes = 300 seconds)
        health_check_interval = 300
        last_health_check = time.time()
        check_count = 0

        # Monitoring loop
        while self.running:
            try:
                self._maybe_run_backup()
                time.sleep(CHECK_INTERVAL)
                check_count += 1
                self.check_and_restart()

                # F3: Run health check every 5 minutes
                if time.time() - last_health_check >= health_check_interval:
                    logger.info(f"Running health check #{check_count}...")
                    healthy = self.check_daemon_health()
                    if healthy:
                        logger.info("Health check passed - all daemons healthy")
                    last_health_check = time.time()

            except KeyboardInterrupt:
                break

        logger.info("Watchdog stopped")


def _is_pid_alive(pid: int) -> bool:
    """Check if a process with the given PID is still running."""
    try:
        import psutil

        return psutil.pid_exists(pid)
    except ImportError:
        # Fallback: try os-level check
        if platform.system() == "Windows":
            try:
                result = subprocess.run(
                    ["tasklist", "/FI", f"PID eq {pid}", "/NH"],
                    capture_output=True,
                    text=True,
                    timeout=5,
                    check=False,
                )
                return str(pid) in result.stdout
            except Exception:
                return True  # Assume alive if we can't check
        else:
            try:
                os.kill(pid, 0)
                return True
            except OSError:
                return False


def check_existing_processes() -> dict[str, dict]:
    """Check if daemons are already running (externally).

    Uses heartbeat files primarily (fast, no subprocess overhead).

    Returns:
        Dict of daemon_name -> {running: bool, pid: int|None, age_seconds: float|None}
    """
    status = {}

    # Primary check: use heartbeat files + verify PID is alive
    for name in DAEMONS:
        heartbeat_file = HEARTBEAT_FILES.get(name)
        if heartbeat_file and heartbeat_file.exists():
            try:
                data = safe_read_json(heartbeat_file) or {}
                last_beat = datetime.fromisoformat(data["timestamp"])
                # Ensure tz-aware for comparison with datetime.now(tz=UTC)
                if last_beat.tzinfo is None:
                    last_beat = last_beat.replace(tzinfo=UTC)
                age = (datetime.now(tz=UTC) - last_beat).total_seconds()
                pid = data.get("pid")

                # Heartbeat fresh but process might be dead (e.g. after --stop-all)
                alive = False
                if age < HEARTBEAT_TIMEOUT and pid:
                    alive = _is_pid_alive(int(pid))

                status[name] = {
                    "running": alive,
                    "pid": pid,
                    "age_seconds": age,
                }
            except Exception as e:
                # P1 FIX: Log heartbeat parsing failures
                logger.debug(f"Heartbeat parsing failed for {name}: {e}")
                status[name] = {"running": False, "pid": None, "age_seconds": None}
        else:
            status[name] = {"running": False, "pid": None, "age_seconds": None}

    return status


def _reset_v4_portfolios() -> None:
    """Reset all V4 paper portfolios: stop daemon, clear state, restart.

    Steps:
    1. Kill paper_trader_v4 PID from heartbeat
    2. Delete portfolio state (data/paper_trading_v4.json)
    3. Delete decision log (data/v4_decisions.jsonl)
    4. Reset circuit breaker to fresh $10K equity
    5. Remove STOP_TRADING kill switch if present
    6. Restart paper_trader_v4 daemon
    """
    base = Path(__file__).parent
    print("\n=== RESET V4 PAPER PORTFOLIOS ===\n")

    # Step 1: Kill paper_trader_v4 if running
    heartbeat_file = HEARTBEAT_FILES["paper_trader_v4"]
    if heartbeat_file.exists():
        data = safe_read_json(heartbeat_file)
        pid = int(data.get("pid", 0)) if data else 0
        if pid and _is_pid_alive(pid):
            print(f"  [1/6] Stopping paper_trader_v4 (PID {pid})...")
            try:
                if platform.system() == "Windows":
                    subprocess.run(
                        ["taskkill", "/F", "/T", "/PID", str(pid)],
                        capture_output=True,
                        timeout=5,
                        check=False,
                    )
                else:
                    os.kill(pid, signal.SIGTERM)
                time.sleep(2)
            except Exception as e:
                print(f"    Warning: could not kill PID {pid}: {e}")
        else:
            print("  [1/6] paper_trader_v4 not running (skip)")
    else:
        print("  [1/6] No heartbeat found (skip)")

    # Step 2: Delete portfolio state
    state_file = base / "data" / "paper_trading_v4.json"
    if state_file.exists():
        state_file.unlink()
        print(f"  [2/6] Deleted {state_file.name}")
    else:
        print(f"  [2/6] {state_file.name} not found (skip)")

    # Step 3: Delete decision log
    decisions_file = base / "data" / "v4_decisions.jsonl"
    if decisions_file.exists():
        decisions_file.unlink()
        print(f"  [3/6] Deleted {decisions_file.name}")
    else:
        print(f"  [3/6] {decisions_file.name} not found (skip)")

    # Step 4: Reset circuit breaker to fresh $10K
    cb_file = base / "data" / "circuit_breaker_state.json"
    now_iso = datetime.now(tz=UTC).isoformat()
    fresh_cb = {
        "day_start_equity": 10000.0,
        "week_start_equity": 10000.0,
        "peak_equity": 10000.0,
        "day_start_timestamp": now_iso,
        "week_start_timestamp": now_iso,
        "halted_until": None,
        "halt_reason": None,
        "halt_breaker": None,
        "trip_history": [],
        "saved_at": now_iso,
    }
    success = safe_write_json(cb_file, fresh_cb, timeout=10.0, indent=2)
    if success:
        print("  [4/6] Reset circuit_breaker_state.json ($10K)")
    else:
        print("  [4/6] WARNING: Failed to write circuit_breaker_state.json")

    # Step 5: Remove kill switch
    if KILL_SWITCH_FILE.exists():
        KILL_SWITCH_FILE.unlink()
        print("  [5/6] Removed STOP_TRADING kill switch")
    else:
        print("  [5/6] No STOP_TRADING file (skip)")

    # Step 6: Restart paper_trader_v4
    print("  [6/6] Starting paper_trader_v4...")
    watchdog = DaemonWatchdog()
    watchdog.start_daemon("paper_trader_v4", skip_kill=True)
    print("  [6/6] paper_trader_v4 started")

    print("\n=== RESET COMPLETE ===")
    print("All 5 portfolios reset to $10K. Decision log cleared.")


def main():
    parser = argparse.ArgumentParser(
        description="Daemon Watchdog - Auto-restart for Trading Daemons"
    )
    parser.add_argument("--status", action="store_true", help="Check daemon status")
    parser.add_argument("--stop-all", action="store_true", help="Stop all daemons")
    parser.add_argument(
        "--restart-all",
        action="store_true",
        help="Restart all daemons (PID-based, kills only known PIDs from heartbeats)",
    )
    parser.add_argument("--start", type=str, help="Start specific daemon")
    parser.add_argument("--stop", type=str, help="Stop specific daemon")
    parser.add_argument("--restart", type=str, help="Restart specific daemon")
    parser.add_argument(
        "--kill-zombies",
        action="store_true",
        help="Kill ALL zombie trading processes (use after battery loss)",
    )
    parser.add_argument(
        "--health-check",
        action="store_true",
        help="Run comprehensive health check (disk, memory, daemons)",
    )
    parser.add_argument(
        "--reset-portfolios",
        action="store_true",
        help="Reset all V4 paper portfolios (stop, clear state+cooling+CB, restart)",
    )

    args = parser.parse_args()

    if args.status:
        # Check external processes
        print("\nChecking for running daemon processes...")
        status = check_existing_processes()

        print("\n" + "=" * 60)
        print("DAEMON STATUS")
        print("=" * 60)

        for name, info in status.items():
            running = info["running"]
            pid = info["pid"]
            age = info["age_seconds"]
            tag = "OK" if running else "STOPPED"
            desc = DAEMONS[name]["description"]
            pid_str = f"PID {pid}" if pid else "no PID"
            age_str = f"{age:.0f}s ago" if age is not None else "no heartbeat"
            print(f"  [{tag:>7}] {name:<20} {pid_str:<12} {age_str:<14} {desc}")

        print("=" * 60)
        return

    if args.kill_zombies:
        # Kill ALL zombie trading processes (aggressive cleanup)
        print("\nKilling ALL zombie trading processes...")
        watchdog = DaemonWatchdog()
        killed = watchdog._kill_all_trading_processes()

        # Verify all stopped
        time.sleep(2)
        if watchdog._verify_all_stopped():
            print(f"SUCCESS: Killed {killed} process(es), all trading processes stopped")
        else:
            print(f"WARNING: Killed {killed} process(es), but some may still be running")
            print("Try running again or manually kill with: taskkill /F /IM python.exe")
        return

    if args.health_check:
        # Run comprehensive health check
        print("\n" + "=" * 60)
        print("COMPREHENSIVE HEALTH CHECK")
        print("=" * 60)

        issues = []
        watchdog = DaemonWatchdog()

        # 1. Check disk space
        try:
            import shutil

            _total, _used, free = shutil.disk_usage(".")
            free_gb = free / (1024**3)
            print(f"\n[DISK] Free space: {free_gb:.1f} GB")
            if free_gb < 1.0:
                issues.append(f"Low disk space: {free_gb:.1f} GB free")
                print("  WARNING: Low disk space!")
            else:
                print("  OK")
        except Exception as e:
            print(f"  Error checking disk: {e}")

        # 2. Check memory usage
        try:
            import psutil

            memory = psutil.virtual_memory()
            used_pct = memory.percent
            print(f"\n[MEMORY] Usage: {used_pct:.1f}%")
            if used_pct > 80:
                issues.append(f"High memory usage: {used_pct:.1f}%")
                print("  WARNING: High memory usage!")
            else:
                print("  OK")
        except ImportError:
            print("\n[MEMORY] psutil not installed, skipping memory check")
        except Exception as e:
            print(f"\n[MEMORY] Error: {e}")

        # 3. Check heartbeat files
        print("\n[HEARTBEATS]")
        for name, hb_file in HEARTBEAT_FILES.items():
            if hb_file.exists():
                try:
                    data = safe_read_json(hb_file) or {}
                    ts_str = data.get("timestamp", "")
                    if ts_str:
                        ts = datetime.fromisoformat(ts_str)
                        if ts.tzinfo is None:
                            ts = ts.replace(tzinfo=UTC)
                        age_min = (datetime.now(tz=UTC) - ts).total_seconds() / 60
                        if age_min > 10:
                            issues.append(f"{name} heartbeat stale ({age_min:.0f} min)")
                            print(f"  {name}: STALE ({age_min:.0f} min old)")
                        else:
                            print(f"  {name}: OK ({age_min:.1f} min old)")
                    else:
                        print(f"  {name}: Missing timestamp")
                except Exception as e:
                    print(f"  {name}: Error - {e}")
            else:
                print(f"  {name}: Missing")

        # 4. Check log file sizes
        print("\n[LOG FILES]")
        log_dir = Path(__file__).resolve().parent / "logs"
        if log_dir.exists():
            for log_file in log_dir.glob("*.log"):
                size_mb = log_file.stat().st_size / (1024**2)
                if size_mb > 100:
                    issues.append(f"Large log file: {log_file.name} ({size_mb:.1f} MB)")
                    print(f"  {log_file.name}: WARNING {size_mb:.1f} MB")
                else:
                    print(f"  {log_file.name}: {size_mb:.1f} MB")

        # 5. Check state files are valid JSON
        print("\n[STATE FILES]")
        data_dir = Path(__file__).resolve().parent / "data"
        for state_file in [
            "paper_trading_v4.json",
            "v4_signals.json",
        ]:
            path = data_dir / state_file
            if path.exists():
                if safe_read_json(path) is not None:
                    print(f"  {state_file}: Valid JSON")
                else:
                    issues.append(f"Corrupt JSON: {state_file}")
                    print(f"  {state_file}: CORRUPT or unreadable")
            else:
                print(f"  {state_file}: Missing (may be OK)")

        # 6. Check daemon processes
        print("\n[PROCESSES]")
        for name, info in check_existing_processes().items():
            running = info["running"]
            pid = info["pid"]
            proc_status = (
                f"Running (PID {pid})" if running and pid else "Running" if running else "Stopped"
            )
            print(f"  {name}: {proc_status}")
            if not running and DAEMONS[name].get("required", True):
                issues.append(f"{name} not running")

        # Summary
        print("\n" + "=" * 60)
        if issues:
            print(f"HEALTH CHECK: {len(issues)} ISSUES FOUND")
            print("=" * 60)
            for issue in issues:
                print(f"  - {issue}")

            # Send Telegram alert
            alert = "<b>HEALTH CHECK ISSUES</b>\n\n"
            for issue in issues:
                alert += f"- {issue}\n"
            watchdog.send_telegram_alert(alert)
        else:
            print("HEALTH CHECK: ALL OK")
            print("=" * 60)

        return

    if args.reset_portfolios:
        _reset_v4_portfolios()
        return

    if args.stop_all:
        print("\nStopping all daemons...")
        watchdog = DaemonWatchdog()

        killed = watchdog._kill_all_trading_processes()
        if killed > 0:
            print(f"  Stopped {killed} process(es)")
        else:
            print("  No trading processes found")
        print("All daemons stopped")
        return

    if args.start:
        # Start a specific daemon (one-shot, no monitoring loop)
        if args.start not in DAEMONS:
            print(f"Unknown daemon: {args.start}")
            print(f"Available: {', '.join(DAEMONS.keys())}")
            return
        watchdog = DaemonWatchdog()
        watchdog.start_daemon(args.start)
        print(f"Started {args.start}")
        return

    if args.stop:
        # Stop a specific daemon
        if args.stop not in DAEMONS:
            print(f"Unknown daemon: {args.stop}")
            print(f"Available: {', '.join(DAEMONS.keys())}")
            return
        watchdog = DaemonWatchdog()
        watchdog._kill_existing_instances(DAEMONS[args.stop]["script"])
        print(f"Stopped {args.stop}")
        return

    if args.restart:
        # Restart a specific daemon
        if args.restart not in DAEMONS:
            print(f"Unknown daemon: {args.restart}")
            print(f"Available: {', '.join(DAEMONS.keys())}")
            return
        watchdog = DaemonWatchdog()
        config = DAEMONS[args.restart]
        print(f"Restarting {args.restart}...")
        watchdog._kill_existing_instances(config["script"])
        time.sleep(config["restart_delay"])
        watchdog.start_daemon(args.restart)
        print(f"Restarted {args.restart}")
        return

    if args.restart_all:
        print("\nRestarting all daemons (PID-based)...")
        watchdog = DaemonWatchdog()

        # Step 1: Kill only KNOWN PIDs from heartbeat files (fast, targeted)
        print("Step 1: Stopping known daemon PIDs...")
        killed = 0
        for name in DAEMONS:
            heartbeat_file = HEARTBEAT_FILES.get(name)
            if not heartbeat_file or not heartbeat_file.exists():
                continue
            data = safe_read_json(heartbeat_file)
            if not data:
                continue
            pid = data.get("pid")
            if not pid:
                continue
            pid = int(pid)
            if not _is_pid_alive(pid):
                continue
            # Kill this specific PID
            try:
                if platform.system() == "Windows":
                    result = subprocess.run(
                        ["taskkill", "/F", "/T", "/PID", str(pid)],
                        capture_output=True,
                        timeout=5,
                        check=False,
                    )
                    if result.returncode == 0:
                        logger.info(f"Killed {name} (PID {pid})")
                        killed += 1
                    else:
                        logger.debug(f"taskkill {name} PID {pid}: rc={result.returncode}")
                else:
                    os.kill(pid, signal.SIGTERM)
                    logger.info(f"Killed {name} (PID {pid})")
                    killed += 1
            except Exception as e:
                logger.debug(f"Could not kill {name} PID {pid}: {e}")

        if killed > 0:
            print(f"  Stopped {killed} daemon(s) by PID")
            time.sleep(2)  # Give processes time to die
        else:
            print("  No running daemons found (PIDs not alive)")

        # Step 2: Start all daemons (skip_kill=True: we already stopped them)
        print("Step 2: Starting daemons...")
        for name in DAEMONS:
            watchdog.start_daemon(name, skip_kill=True)
            print(f"  Started: {name}")
            time.sleep(5)  # Let it initialize before next

        print("\nAll daemons restarted successfully")
        return

    # Run watchdog monitoring loop (default behavior)
    # C1 FIX: Acquire singleton lock to prevent multiple instances
    if not _acquire_singleton_lock():
        print("ERROR: Another watchdog instance is already running.")
        print("Use --status to check, or --kill-zombies to clean up stuck processes.")
        sys.exit(1)

    try:
        watchdog = DaemonWatchdog()
        watchdog.run()
    finally:
        _release_singleton_lock()


if __name__ == "__main__":
    main()
