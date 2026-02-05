#!/usr/bin/env python3
"""
Daemon Watchdog - Auto-restart for Trading Daemons
===================================================
Monitors and automatically restarts crashed daemons.

Daemons monitored:
- paper_trader_v4.py: Paper trading (V4 - 5 portfolios: CON/HYB/SMART/CARVER/MAX, uses src/core)
- telegram_daemon.py: Telegram bot
- paper_trader_ib_live.py: IBKR Independent Live Trader (HYBRID strategy)

Usage:
    python daemon_watchdog.py              # Run watchdog
    python daemon_watchdog.py --status     # Check daemon status
    python daemon_watchdog.py --stop-all   # Stop all daemons
    python daemon_watchdog.py --restart <name>  # Restart specific daemon
    python daemon_watchdog.py --restart-all     # Restart all daemons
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
from datetime import datetime
from pathlib import Path

# Configure logging
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [WATCHDOG] %(message)s",
    datefmt="%Y-%m-%d %H:%M:%S",
)
logger = logging.getLogger(__name__)

# Daemon configurations
DAEMONS = {
    "paper_trader_v4": {
        "script": "paper_trader_v4.py",
        "description": "Paper Trader V4 (CON/HYB/SMART/CARVER/MAX - uses src/core)",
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
    "paper_trader_ib_live": {
        "script": "paper_trader_ib_live.py",
        "description": "IBKR Independent Live Trader (HYBRID)",
        "required": False,  # Optional - only if IB Gateway is running
        "restart_delay": 20,  # longer delay for IBKR reconnection
        "max_restarts": 3,
    },
}


# H2 FIX: Load watchdog config from config.yaml
def _load_watchdog_config():
    """Load watchdog configuration from config.yaml."""
    config_file = Path(__file__).parent / "config.yaml"
    if config_file.exists():
        try:
            import yaml

            with open(config_file, encoding="utf-8") as f:
                config = yaml.safe_load(f)
            daemon_cfg = config.get("daemon", {})
            return {
                "check_interval": daemon_cfg.get("check_interval_seconds", 30),
                "heartbeat_timeout": daemon_cfg.get("heartbeat_timeout_seconds", 120),
            }
        except Exception:
            pass
    return {"check_interval": 30, "heartbeat_timeout": 120}


_watchdog_cfg = _load_watchdog_config()

# Watchdog check interval (seconds)
CHECK_INTERVAL = _watchdog_cfg["check_interval"]

# Heartbeat monitoring
HEARTBEAT_TIMEOUT = _watchdog_cfg[
    "heartbeat_timeout"
]  # From config.yaml, default 2 minutes
HEARTBEAT_FILES = {
    "paper_trader_v4": Path(__file__).parent / "data" / "heartbeat_v4.json",
    "paper_trader_ib_live": Path(__file__).parent / "data" / "heartbeat_ib_live.json",
    "telegram_daemon": Path(__file__).parent / "data" / "heartbeat_telegram.json",
}

# Kill switch file
KILL_SWITCH_FILE = Path(__file__).parent / "STOP_TRADING"

# C1 FIX: PID file for singleton instance (prevents multiple watchdogs)
PID_FILE = Path(__file__).parent / "data" / "watchdog.pid"


def _acquire_singleton_lock() -> bool:
    """
    Acquire singleton lock using PID file.

    Returns True if lock acquired (we're the only instance).
    Returns False if another instance is running.
    """
    pid_dir = PID_FILE.parent
    pid_dir.mkdir(exist_ok=True)

    if PID_FILE.exists():
        try:
            with open(PID_FILE, encoding="utf-8") as f:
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
    try:
        with open(PID_FILE, "w", encoding="utf-8") as f:
            f.write(str(os.getpid()))
        logger.debug(f"Acquired singleton lock (PID {os.getpid()})")
        return True
    except Exception as e:
        logger.error(f"Could not write PID file: {e}")
        return False


def _release_singleton_lock():
    """Release the singleton lock by removing PID file."""
    try:
        if PID_FILE.exists():
            PID_FILE.unlink()
            logger.debug("Released singleton lock")
    except Exception as e:
        logger.warning(f"Could not remove PID file: {e}")


class DaemonWatchdog:
    """Monitors and restarts trading daemons."""

    def __init__(self):
        self.base_path = Path(__file__).parent
        self.processes: dict[str, subprocess.Popen] = {}
        self.restart_counts: dict[str, list[datetime]] = {name: [] for name in DAEMONS}
        self.running = True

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

    def _signal_handler(self, signum, frame):
        """Handle shutdown signals."""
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
        now = datetime.now()
        self.restart_counts[name] = [
            t for t in self.restart_counts[name] if (now - t).total_seconds() < 3600
        ]

        return len(self.restart_counts[name]) < max_restarts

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

        # Only allow alphanumeric, underscore, dash, and .py extension
        safe_name = "".join(c for c in script_name if c.isalnum() or c in "_-.py")
        if safe_name != script_name:
            logger.warning(f"Script name contains invalid characters: {script_name}")
            return 0

        if platform.system() == "Windows":
            try:
                # Use Get-CimInstance (faster than Get-WmiObject, available since PS 3.0)
                # Filter by command line containing script name
                ps_cmd = (
                    f"Get-CimInstance Win32_Process -Filter \"CommandLine like '%{script_name}%'\" | "
                    f"Where-Object {{ $_.ProcessId -ne {os.getpid()} }} | "
                    "Select-Object ProcessId, CommandLine"  # H3 FIX: Include CommandLine for verification
                )
                result = subprocess.run(
                    ["powershell", "-NoProfile", "-Command", ps_cmd],
                    capture_output=True,
                    text=True,
                    timeout=10,  # Get-CimInstance is faster than Get-WmiObject
                )

                # Parse output: each line has PID and CommandLine
                lines = result.stdout.strip().split("\n")
                for line in lines:
                    parts = line.strip().split(None, 1)  # Split on first whitespace
                    if not parts or not parts[0].isdigit():
                        continue
                    pid = parts[0]

                    # H3 FIX: Verify command line still contains script name (TOCTOU mitigation)
                    try:
                        verify_cmd = f"(Get-Process -Id {pid} -ErrorAction SilentlyContinue).CommandLine"
                        verify_result = subprocess.run(
                            ["powershell", "-NoProfile", "-Command", verify_cmd],
                            capture_output=True,
                            text=True,
                            timeout=3,
                        )
                        if script_name not in verify_result.stdout:
                            logger.debug(
                                f"PID {pid} no longer matches {script_name}, skipping"
                            )
                            continue
                    except Exception as e:
                        # P1 FIX: Log verification failures instead of silently continuing
                        logger.debug(f"PID verification failed for {pid}: {e}")
                        continue

                    try:
                        # taskkill is fast and reliable
                        subprocess.run(
                            ["taskkill", "/F", "/PID", pid],
                            capture_output=True,
                            timeout=3,
                        )
                        logger.info(
                            f"Killed existing instance of {script_name} (PID: {pid})"
                        )
                        killed += 1
                    except subprocess.TimeoutExpired:
                        logger.warning(f"Timeout killing PID {pid}")
                    except Exception as e:
                        logger.debug(f"Could not kill PID {pid}: {e}")
            except subprocess.TimeoutExpired:
                logger.warning(
                    f"Timeout checking for existing instances of {script_name}"
                )
            except Exception as e:
                logger.warning(f"Error checking for existing instances: {e}")
        else:
            try:
                result = subprocess.run(
                    ["pkill", "-f", script_name], capture_output=True, timeout=5
                )
                if result.returncode == 0:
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
                )

                pids_to_kill = []
                lines = result.stdout.strip().split("\n")
                for line in lines[1:]:  # Skip header row
                    if not line.strip():
                        continue
                    # CSV format: "ProcessId","CommandLine"
                    # Parse carefully - CommandLine may contain quotes and commas
                    line = line.strip()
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

                    if pid == current_pid:
                        continue

                    cmdline_lower = cmdline.lower()

                    # Check if this is one of our trading processes
                    should_kill = False
                    for pattern in script_patterns:
                        if pattern.lower() in cmdline_lower:
                            should_kill = True
                            break
                    if not should_kill and "tradebot" in cmdline_lower:
                        should_kill = True
                    if not should_kill and "13_claude" in cmdline_lower:
                        should_kill = True

                    if should_kill:
                        pids_to_kill.append(pid)

                # Kill found processes
                for pid in pids_to_kill:
                    try:
                        subprocess.run(
                            ["taskkill", "/F", "/PID", str(pid)],
                            capture_output=True,
                            timeout=5,
                        )
                        logger.info(f"Killed trading process PID {pid}")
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
                    result = subprocess.run(
                        ["pkill", "-f", pattern], capture_output=True, timeout=5
                    )
                    if result.returncode == 0:
                        killed += 1
                except Exception as e:
                    # P1 FIX: Log pkill failures
                    logger.debug(f"pkill failed for pattern {pattern}: {e}")
            try:
                subprocess.run(
                    ["pkill", "-f", "tradebot"], capture_output=True, timeout=5
                )
            except Exception as e:
                # P1 FIX: Log pkill failures
                logger.debug(f"pkill failed for 'tradebot': {e}")

        if killed > 0:
            logger.info(f"Killed {killed} trading process(es)")
            time.sleep(2)

        return killed

    def _check_and_add_pid(
        self, data: dict, current_pid: int, script_patterns: list, pids_to_kill: list
    ):
        """Helper to check if a process should be killed and add to list (legacy)."""
        pid_str = data.get("pid", "")
        if not pid_str or not pid_str.isdigit():
            return

        pid = int(pid_str)
        if pid == current_pid:
            return

        cmdline = data.get("cmdline", "").lower()
        exepath = data.get("exepath", "").lower()

        # Check 1: Script name in CommandLine
        for pattern in script_patterns:
            if pattern.lower() in cmdline:
                pids_to_kill.append(pid)
                logger.debug(f"PID {pid} matches script pattern: {pattern}")
                return

        # Check 2: 'tradebot' in CommandLine or ExecutablePath
        if "tradebot" in cmdline or "tradebot" in exepath:
            pids_to_kill.append(pid)
            logger.debug(f"PID {pid} matches tradebot directory")
            return

        # Check 3: Our specific directory patterns
        dir_patterns = ["13_claude", "13-claude", "claude.ai"]
        for pattern in dir_patterns:
            if pattern in cmdline or pattern in exepath:
                pids_to_kill.append(pid)
                logger.debug(f"PID {pid} matches directory pattern: {pattern}")
                return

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
                )

                lines = result.stdout.strip().split("\n")
                for line in lines[1:]:  # Skip header row
                    if not line.strip():
                        continue
                    # CSV format: "ProcessId","CommandLine"
                    line = line.strip()
                    if line.startswith('"'):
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

                return True
            except Exception as e:
                logger.warning(f"Error verifying processes: {e}")
                return True  # Assume stopped if we can't check
        else:
            for pattern in script_patterns:
                result = subprocess.run(["pgrep", "-f", pattern], capture_output=True)
                if result.returncode == 0:
                    return False
            return True

    def start_daemon(self, name: str) -> bool:
        """Start a specific daemon."""
        if name not in DAEMONS:
            logger.error(f"Unknown daemon: {name}")
            return False

        config = DAEMONS[name]
        script_path = self.base_path / config["script"]

        if not script_path.exists():
            logger.error(f"Script not found: {script_path}")
            return False

        # Kill any existing instances first to prevent duplicates
        self._kill_existing_instances(config["script"])

        try:
            # Build command with optional args
            cmd = [sys.executable, str(script_path)]
            if "args" in config:
                cmd.extend(config["args"])

            # Start the process
            proc = subprocess.Popen(
                cmd,
                cwd=str(self.base_path),
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                creationflags=subprocess.CREATE_NEW_PROCESS_GROUP
                if os.name == "nt"
                else 0,
            )

            self.processes[name] = proc
            logger.info(f"Started {name} (PID: {proc.pid}) - {config['description']}")
            return True

        except Exception as e:
            logger.error(f"Failed to start {name}: {e}")
            return False

    def stop_daemon(self, name: str) -> bool:
        """Stop a specific daemon."""
        if name not in self.processes or self.processes[name] is None:
            return True

        proc = self.processes[name]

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
            self.restart_counts[name].append(datetime.now())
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

    def _check_heartbeat(self, name: str) -> dict | None:
        """
        Check if daemon's heartbeat is recent.
        Returns heartbeat data if alive, None if stale/missing.
        """
        heartbeat_file = HEARTBEAT_FILES.get(name)
        if not heartbeat_file or not heartbeat_file.exists():
            return None

        try:
            with open(heartbeat_file, encoding="utf-8") as f:  # M-IO FIX
                data = json.load(f)

            last_beat = datetime.fromisoformat(data["timestamp"])
            # Handle timezone-aware datetimes by stripping tzinfo for comparison
            if last_beat.tzinfo is not None:
                last_beat = last_beat.replace(tzinfo=None)
            age_seconds = (datetime.now() - last_beat).total_seconds()

            if age_seconds > HEARTBEAT_TIMEOUT:
                logger.warning(f"{name} heartbeat stale ({age_seconds:.0f}s old)")
                return None

            data["age_seconds"] = age_seconds
            return data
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
                    logger.warning(f"{name} is not running!")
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
        for name in HEARTBEAT_FILES:
            heartbeat_file = HEARTBEAT_FILES[name]
            if not heartbeat_file.exists():
                issues.append(f"{name}: heartbeat file missing")
                continue

            try:
                with open(heartbeat_file, encoding="utf-8") as f:  # M-IO FIX
                    data = json.load(f)

                timestamp_str = data.get("timestamp")
                if not timestamp_str:
                    issues.append(f"{name}: timestamp missing")
                    continue

                ts = datetime.fromisoformat(timestamp_str)
                # Handle timezone-aware datetimes by stripping tzinfo for comparison
                if ts.tzinfo is not None:
                    ts = ts.replace(tzinfo=None)
                age_minutes = (datetime.now() - ts).total_seconds() / 60

                if age_minutes > 10:
                    issues.append(
                        f"{name} no responde (ultimo heartbeat: {age_minutes:.0f} min)"
                    )

                # Check status
                status = data.get("status", "unknown")
                if status == "stopped":
                    issues.append(f"{name} esta detenido")
                elif status == "paused":
                    issues.append(f"{name} esta pausado (kill switch?)")

            except json.JSONDecodeError:
                issues.append(f"{name}: heartbeat file corrupto")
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
            alert += f"\nTimestamp: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}"
            self.send_telegram_alert(alert)
            logger.warning(f"Health check found {len(issues)} issues")
            return False

        return True

    def get_status(self) -> dict[str, dict]:
        """Get status of all daemons including heartbeat info."""
        status = {}
        for name, config in DAEMONS.items():
            running = self._is_process_running(name)
            pid = self.processes.get(name)
            pid = pid.pid if pid and running else None

            restarts = len(self.restart_counts[name])
            heartbeat = self._check_heartbeat(name)

            status[name] = {
                "running": running,
                "pid": pid,
                "description": config["description"],
                "restarts_last_hour": restarts,
                "heartbeat": heartbeat,
                "healthy": running
                and (heartbeat is not None or name not in HEARTBEAT_FILES),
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
        HEALTH_CHECK_INTERVAL = 300
        last_health_check = time.time()
        check_count = 0

        # Monitoring loop
        while self.running:
            try:
                time.sleep(CHECK_INTERVAL)
                check_count += 1
                self.check_and_restart()

                # F3: Run health check every 5 minutes
                if time.time() - last_health_check >= HEALTH_CHECK_INTERVAL:
                    logger.info(f"Running health check #{check_count}...")
                    healthy = self.check_daemon_health()
                    if healthy:
                        logger.info("Health check passed - all daemons healthy")
                    last_health_check = time.time()

            except KeyboardInterrupt:
                break

        logger.info("Watchdog stopped")


def check_existing_processes() -> dict[str, bool]:
    """Check if daemons are already running (externally).

    Uses heartbeat files primarily (fast, no subprocess overhead).
    Falls back to process check only if needed.
    """
    status = {}

    # Primary check: use heartbeat files (fast, no subprocess)
    for name, _config in DAEMONS.items():
        heartbeat_file = HEARTBEAT_FILES.get(name)
        if heartbeat_file and heartbeat_file.exists():
            try:
                with open(heartbeat_file, encoding="utf-8") as f:  # M-IO FIX
                    data = json.load(f)
                last_beat = datetime.fromisoformat(data["timestamp"])
                # Handle timezone-aware datetimes
                if last_beat.tzinfo is not None:
                    last_beat = last_beat.replace(tzinfo=None)
                age = (datetime.now() - last_beat).total_seconds()
                status[name] = age < HEARTBEAT_TIMEOUT
            except Exception as e:
                # P1 FIX: Log heartbeat parsing failures
                logger.debug(f"Heartbeat parsing failed for {name}: {e}")
                status[name] = False
        else:
            status[name] = False

    return status


def main():
    parser = argparse.ArgumentParser(
        description="Daemon Watchdog - Auto-restart for Trading Daemons"
    )
    parser.add_argument("--status", action="store_true", help="Check daemon status")
    parser.add_argument("--stop-all", action="store_true", help="Stop all daemons")
    parser.add_argument(
        "--restart-all", action="store_true", help="Restart all daemons"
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

    args = parser.parse_args()

    if args.status:
        # Check external processes
        print("\nChecking for running daemon processes...")
        status = check_existing_processes()

        print("\n" + "=" * 60)
        print("DAEMON STATUS (External Check)")
        print("=" * 60)

        for name, running in status.items():
            emoji = "OK" if running else "STOPPED"
            desc = DAEMONS[name]["description"]
            print(f"[{emoji}] {name}: {desc}")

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
            print(
                f"SUCCESS: Killed {killed} process(es), all trading processes stopped"
            )
        else:
            print(
                f"WARNING: Killed {killed} process(es), but some may still be running"
            )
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

            total, used, free = shutil.disk_usage(".")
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
                    with open(hb_file, encoding="utf-8") as f:  # M-IO FIX
                        data = json.load(f)
                    ts_str = data.get("timestamp", "")
                    if ts_str:
                        ts = datetime.fromisoformat(ts_str)
                        if ts.tzinfo:
                            ts = ts.replace(tzinfo=None)
                        age_min = (datetime.now() - ts).total_seconds() / 60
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
            "paper_trading_v3.json",
            "paper_trading_ib_live.json",
            "v3_signals.json",
        ]:
            path = data_dir / state_file
            if path.exists():
                try:
                    with open(path, encoding="utf-8") as f:  # M-IO FIX
                        json.load(f)
                    print(f"  {state_file}: Valid JSON")
                except json.JSONDecodeError as e:
                    issues.append(f"Corrupt JSON: {state_file}")
                    print(f"  {state_file}: CORRUPT - {e}")
            else:
                print(f"  {state_file}: Missing (may be OK)")

        # 6. Check daemon processes
        print("\n[PROCESSES]")
        for name, running in check_existing_processes().items():
            status = "Running" if running else "Stopped"
            print(f"  {name}: {status}")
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

    if args.stop_all:
        print("\nStopping all daemons (aggressive mode)...")
        watchdog = DaemonWatchdog()

        # First try normal stop for each daemon
        for name, config in DAEMONS.items():
            watchdog._kill_existing_instances(config["script"])
            print(f"Stopped: {name}")

        # Then kill any remaining zombies
        time.sleep(1)
        zombies_killed = watchdog._kill_all_trading_processes()
        if zombies_killed > 0:
            print(f"Also killed {zombies_killed} zombie process(es)")

        # Verify all stopped
        time.sleep(2)
        if watchdog._verify_all_stopped():
            print("All daemons stopped successfully")
        else:
            print("WARNING: Some processes may still be running")
            print("Run: python daemon_watchdog.py --kill-zombies")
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
        # Restart all daemons with aggressive zombie cleanup
        print("\nRestarting all daemons (with zombie cleanup)...")
        watchdog = DaemonWatchdog()

        # Step 1: Kill ALL trading processes aggressively
        print("Step 1: Killing all trading processes...")

        # First pass: kill by script name
        for name, config in DAEMONS.items():
            watchdog._kill_existing_instances(config["script"])
            print(f"  Stopped: {name}")

        # Wait for processes to die
        print("  Waiting for processes to terminate...")
        time.sleep(3)

        # Second pass: kill any zombies
        zombies = watchdog._kill_all_trading_processes()
        if zombies > 0:
            print(f"  Killed {zombies} additional zombie(s)")
            time.sleep(2)

        # Third pass: verify and force kill if needed
        max_retries = 3
        for retry in range(max_retries):
            if watchdog._verify_all_stopped():
                print("  All processes stopped successfully")
                break
            else:
                print(
                    f"  Retry {retry + 1}/{max_retries}: Some processes still running..."
                )
                watchdog._kill_all_trading_processes()
                time.sleep(2)
        else:
            print("  WARNING: Could not stop all processes. Continuing anyway...")

        # Step 2: Start all daemons (one at a time, with verification)
        print("Step 2: Starting daemons...")
        for name in DAEMONS:
            # Kill any instance that might have respawned
            config = DAEMONS[name]
            watchdog._kill_existing_instances(config["script"])
            time.sleep(1)

            # Now start fresh
            watchdog.start_daemon(name)
            print(f"  Started: {name}")
            time.sleep(2)  # Let it initialize before next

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
