#!/usr/bin/env python3
"""
Daemon Watchdog - Auto-restart for Trading Daemons
===================================================
Monitors and automatically restarts crashed daemons.

Daemons monitored:
- paper_trader_v3.py: Paper trading (V3 - 5 portfolios)
- telegram_daemon.py: Telegram bot
- paper_trader_ib.py: IBKR HYBRID Mirror (optional, stocks only)

Usage:
    python daemon_watchdog.py              # Run watchdog
    python daemon_watchdog.py --status     # Check daemon status
    python daemon_watchdog.py --stop-all   # Stop all daemons
    python daemon_watchdog.py --restart <name>  # Restart specific daemon
    python daemon_watchdog.py --restart-all     # Restart all daemons
"""

import argparse
import json
import logging
import os
import signal
import subprocess
import sys
import time
from datetime import datetime
from pathlib import Path
from typing import Dict, List, Optional

# Configure logging
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s [WATCHDOG] %(message)s',
    datefmt='%Y-%m-%d %H:%M:%S'
)
logger = logging.getLogger(__name__)

# Daemon configurations
DAEMONS = {
    'paper_trader_v3': {
        'script': 'paper_trader_v3.py',
        'description': 'Paper Trader V3 (AGG/CON/SMART/CARVER/HYBRID)',
        'required': True,
        'restart_delay': 10,
        'max_restarts': 5,
    },
    'telegram_daemon': {
        'script': 'telegram_daemon.py',
        'description': 'Telegram Bot',
        'required': True,
        'restart_delay': 15,  # longer delay for Telegram API
        'max_restarts': 3,
    },
    'paper_trader_ib': {
        'script': 'paper_trader_ib.py',
        'description': 'IBKR HYBRID Mirror (stocks only)',
        'required': False,  # Optional - only if IB Gateway is running
        'restart_delay': 20,  # longer delay for IBKR reconnection
        'max_restarts': 3,
    },
}

# Watchdog check interval (seconds)
CHECK_INTERVAL = 30

# Heartbeat monitoring
HEARTBEAT_TIMEOUT = 300  # 5 minutes - consider daemon dead if no heartbeat
HEARTBEAT_FILES = {
    'paper_trader_v3': Path(__file__).parent / 'data' / 'heartbeat_v3.json',
    'paper_trader_ib': Path(__file__).parent / 'data' / 'heartbeat_ibkr.json',
    'telegram_daemon': Path(__file__).parent / 'data' / 'heartbeat_telegram.json',
}

# Kill switch file
KILL_SWITCH_FILE = Path(__file__).parent / 'STOP_TRADING'


class DaemonWatchdog:
    """Monitors and restarts trading daemons."""

    def __init__(self):
        self.base_path = Path(__file__).parent
        self.processes: Dict[str, subprocess.Popen] = {}
        self.restart_counts: Dict[str, List[datetime]] = {name: [] for name in DAEMONS}
        self.running = True

        # Setup signal handlers for graceful shutdown
        signal.signal(signal.SIGINT, self._signal_handler)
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
        max_restarts = config['max_restarts']

        # Clean old restart records (older than 1 hour)
        now = datetime.now()
        self.restart_counts[name] = [
            t for t in self.restart_counts[name]
            if (now - t).total_seconds() < 3600
        ]

        return len(self.restart_counts[name]) < max_restarts

    def _kill_existing_instances(self, script_name: str) -> int:
        """Kill any existing instances of a script to prevent duplicates."""
        import platform
        killed = 0

        if platform.system() == 'Windows':
            try:
                # Get PIDs of matching processes using WMI with timeout
                result = subprocess.run(
                    ['powershell', '-Command',
                     f"Get-WmiObject Win32_Process -Filter \"commandline like '%{script_name}%' AND Name = 'python.exe'\" | "
                     f"Where-Object {{ $_.ProcessId -ne {os.getpid()} }} | "
                     "Select-Object -ExpandProperty ProcessId"],
                    capture_output=True,
                    text=True,
                    timeout=15  # 15 second timeout to prevent hangs
                )
                pids = [p.strip() for p in result.stdout.strip().split('\n') if p.strip().isdigit()]

                for pid in pids:
                    try:
                        subprocess.run(
                            ['powershell', '-Command', f'Stop-Process -Id {pid} -Force'],
                            capture_output=True,
                            timeout=5
                        )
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
                result = subprocess.run(['pkill', '-f', script_name], capture_output=True, timeout=5)
                if result.returncode == 0:
                    killed += 1
            except subprocess.TimeoutExpired:
                logger.warning(f"Timeout killing {script_name}")
            except Exception as e:
                logger.debug(f"pkill failed for {script_name}: {e}")

        if killed > 0:
            time.sleep(1)  # Give processes time to die
        return killed

    def start_daemon(self, name: str) -> bool:
        """Start a specific daemon."""
        if name not in DAEMONS:
            logger.error(f"Unknown daemon: {name}")
            return False

        config = DAEMONS[name]
        script_path = self.base_path / config['script']

        if not script_path.exists():
            logger.error(f"Script not found: {script_path}")
            return False

        # Kill any existing instances first to prevent duplicates
        self._kill_existing_instances(config['script'])

        try:
            # Build command with optional args
            cmd = [sys.executable, str(script_path)]
            if 'args' in config:
                cmd.extend(config['args'])

            # Start the process
            proc = subprocess.Popen(
                cmd,
                cwd=str(self.base_path),
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                creationflags=subprocess.CREATE_NEW_PROCESS_GROUP if os.name == 'nt' else 0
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
        time.sleep(config['restart_delay'])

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

    def _check_heartbeat(self, name: str) -> Optional[dict]:
        """
        Check if daemon's heartbeat is recent.
        Returns heartbeat data if alive, None if stale/missing.
        """
        heartbeat_file = HEARTBEAT_FILES.get(name)
        if not heartbeat_file or not heartbeat_file.exists():
            return None

        try:
            with open(heartbeat_file) as f:
                data = json.load(f)

            last_beat = datetime.fromisoformat(data['timestamp'])
            # Handle timezone-aware datetimes by stripping tzinfo for comparison
            if last_beat.tzinfo is not None:
                last_beat = last_beat.replace(tzinfo=None)
            age_seconds = (datetime.now() - last_beat).total_seconds()

            if age_seconds > HEARTBEAT_TIMEOUT:
                logger.warning(f"{name} heartbeat stale ({age_seconds:.0f}s old)")
                return None

            data['age_seconds'] = age_seconds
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
                if config['required']:
                    logger.warning(f"{name} is not running!")
                    self.restart_daemon(name)

            # Case 2: Process running but heartbeat stale (hung process)
            elif heartbeat is None and name in HEARTBEAT_FILES:
                logger.warning(f"{name} appears hung (no heartbeat)!")
                self.restart_daemon(name)

            # Case 3: Process running and heartbeat OK
            elif heartbeat:
                age = heartbeat.get('age_seconds', 0)
                status = heartbeat.get('status', 'unknown')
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
        token = os.environ.get('TELEGRAM_BOT_TOKEN')
        chat_id = os.environ.get('TELEGRAM_CHAT_ID')

        if not token or not chat_id:
            logger.debug("Telegram credentials not configured")
            return False

        try:
            import requests
            url = f"https://api.telegram.org/bot{token}/sendMessage"
            response = requests.post(url, json={
                'chat_id': chat_id,
                'text': message,
                'parse_mode': 'HTML'
            }, timeout=10)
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
                with open(heartbeat_file) as f:
                    data = json.load(f)

                timestamp_str = data.get('timestamp')
                if not timestamp_str:
                    issues.append(f"{name}: timestamp missing")
                    continue

                ts = datetime.fromisoformat(timestamp_str)
                # Handle timezone-aware datetimes by stripping tzinfo for comparison
                if ts.tzinfo is not None:
                    ts = ts.replace(tzinfo=None)
                age_minutes = (datetime.now() - ts).total_seconds() / 60

                if age_minutes > 10:
                    issues.append(f"{name} no responde (ultimo heartbeat: {age_minutes:.0f} min)")

                # Check status
                status = data.get('status', 'unknown')
                if status == 'stopped':
                    issues.append(f"{name} esta detenido")
                elif status == 'paused':
                    issues.append(f"{name} esta pausado (kill switch?)")

            except json.JSONDecodeError:
                issues.append(f"{name}: heartbeat file corrupto")
            except Exception as e:
                issues.append(f"{name}: error leyendo heartbeat - {e}")

        # Check if processes are running
        for name, config in DAEMONS.items():
            if not self._is_process_running(name) and config['required']:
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

    def get_status(self) -> Dict[str, dict]:
        """Get status of all daemons including heartbeat info."""
        status = {}
        for name, config in DAEMONS.items():
            running = self._is_process_running(name)
            pid = self.processes.get(name)
            pid = pid.pid if pid and running else None

            restarts = len(self.restart_counts[name])
            heartbeat = self._check_heartbeat(name)

            status[name] = {
                'running': running,
                'pid': pid,
                'description': config['description'],
                'restarts_last_hour': restarts,
                'heartbeat': heartbeat,
                'healthy': running and (heartbeat is not None or name not in HEARTBEAT_FILES),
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
            if info['healthy']:
                status_str = "HEALTHY"
            elif info['running']:
                status_str = "RUNNING (no heartbeat)"
            else:
                status_str = "STOPPED"

            pid_str = f"PID: {info['pid']}" if info['pid'] else "Not running"
            restarts = info['restarts_last_hour']

            print(f"\n[{status_str}] {name}")
            print(f"     {info['description']}")
            print(f"     {pid_str}")

            # Heartbeat info
            hb = info.get('heartbeat')
            if hb:
                age = hb.get('age_seconds', 0)
                hb_status = hb.get('status', 'unknown')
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


def check_existing_processes() -> Dict[str, bool]:
    """Check if daemons are already running (externally)."""
    import platform

    status = {}

    if platform.system() == 'Windows':
        for name, config in DAEMONS.items():
            script = config['script']
            try:
                # Use tasklist which is faster than WMI
                # tasklist /FI "IMAGENAME eq python.exe" /FO CSV /NH
                result = subprocess.run(
                    ['tasklist', '/FI', 'IMAGENAME eq python.exe', '/FO', 'CSV', '/NH'],
                    capture_output=True,
                    text=True,
                    timeout=10  # 10 second timeout to prevent MCP hangs
                )
                # Check if script name appears in any process command line
                # Note: tasklist doesn't show command line, so we use a heuristic
                # based on heartbeat files instead for more accurate status
                heartbeat_file = HEARTBEAT_FILES.get(name)
                if heartbeat_file and heartbeat_file.exists():
                    try:
                        with open(heartbeat_file) as f:
                            data = json.load(f)
                        last_beat = datetime.fromisoformat(data['timestamp'])
                        age = (datetime.now() - last_beat).total_seconds()
                        status[name] = age < HEARTBEAT_TIMEOUT
                    except Exception:
                        status[name] = False
                else:
                    # No heartbeat file - check if python.exe is running
                    status[name] = 'python.exe' in result.stdout
            except subprocess.TimeoutExpired:
                logger.warning(f"Timeout checking process status for {name}")
                status[name] = False
            except Exception:
                status[name] = False
    else:
        for name, config in DAEMONS.items():
            script = config['script']
            try:
                result = subprocess.run(
                    ['pgrep', '-f', script],
                    capture_output=True,
                    timeout=5
                )
                status[name] = result.returncode == 0
            except subprocess.TimeoutExpired:
                status[name] = False
            except Exception:
                status[name] = False

    return status


def main():
    parser = argparse.ArgumentParser(description="Daemon Watchdog - Auto-restart for Trading Daemons")
    parser.add_argument('--status', action='store_true', help='Check daemon status')
    parser.add_argument('--stop-all', action='store_true', help='Stop all daemons')
    parser.add_argument('--restart-all', action='store_true', help='Restart all daemons')
    parser.add_argument('--start', type=str, help='Start specific daemon')
    parser.add_argument('--stop', type=str, help='Stop specific daemon')
    parser.add_argument('--restart', type=str, help='Restart specific daemon')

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
            desc = DAEMONS[name]['description']
            print(f"[{emoji}] {name}: {desc}")

        print("=" * 60)
        return

    if args.stop_all:
        print("\nStopping all daemons...")
        import platform

        if platform.system() == 'Windows':
            for name, config in DAEMONS.items():
                script = config['script']
                try:
                    # Use PowerShell with timeout to prevent hangs
                    subprocess.run(
                        ['powershell', '-Command',
                         f"Get-WmiObject Win32_Process -Filter \"commandline like '%{script}%'\" | "
                         "ForEach-Object { $_.Terminate() }"],
                        capture_output=True,
                        timeout=15
                    )
                    print(f"Stopped: {name}")
                except subprocess.TimeoutExpired:
                    print(f"Timeout stopping: {name}")
        else:
            for name, config in DAEMONS.items():
                subprocess.run(['pkill', '-f', config['script']], capture_output=True)
                print(f"Stopped: {name}")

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
        watchdog._kill_existing_instances(DAEMONS[args.stop]['script'])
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
        watchdog._kill_existing_instances(config['script'])
        time.sleep(config['restart_delay'])
        watchdog.start_daemon(args.restart)
        print(f"Restarted {args.restart}")
        return

    if args.restart_all:
        # Restart all daemons
        print("\nRestarting all daemons...")
        watchdog = DaemonWatchdog()

        # Stop all first
        for name, config in DAEMONS.items():
            watchdog._kill_existing_instances(config['script'])
            print(f"Stopped: {name}")

        # Wait a moment
        time.sleep(3)

        # Start all
        for name, config in DAEMONS.items():
            time.sleep(config['restart_delay'])
            watchdog.start_daemon(name)
            print(f"Started: {name}")

        print("\nAll daemons restarted")
        return

    # Run watchdog monitoring loop (default behavior)
    watchdog = DaemonWatchdog()
    watchdog.run()


if __name__ == "__main__":
    main()
