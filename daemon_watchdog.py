#!/usr/bin/env python3
"""
Daemon Watchdog - Auto-restart for Trading Daemons
===================================================
Monitors and automatically restarts crashed daemons.

Daemons monitored:
- trader_daemon.py: Signal scanner (V1)
- paper_trader_v2.py: Paper trading (V2)
- telegram_daemon.py: Telegram bot

Usage:
    python daemon_watchdog.py              # Run watchdog
    python daemon_watchdog.py --status     # Check daemon status
    python daemon_watchdog.py --stop-all   # Stop all daemons
"""

import subprocess
import time
import os
import sys
import signal
import argparse
import logging
from datetime import datetime
from pathlib import Path
from typing import Dict, Optional, List

# Configure logging
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s [WATCHDOG] %(message)s',
    datefmt='%Y-%m-%d %H:%M:%S'
)
logger = logging.getLogger(__name__)

# Daemon configurations
DAEMONS = {
    'trader_daemon': {
        'script': 'trader_daemon.py',
        'description': 'Signal Scanner (V1)',
        'required': True,
        'restart_delay': 10,  # seconds before restart
        'max_restarts': 5,    # max restarts per hour
    },
    'paper_trader_v2': {
        'script': 'paper_trader_v2.py',
        'description': 'Paper Trader (V2)',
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
}

# Watchdog check interval (seconds)
CHECK_INTERVAL = 30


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

        try:
            # Start the process
            proc = subprocess.Popen(
                [sys.executable, str(script_path)],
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

    def check_and_restart(self):
        """Check all daemons and restart any that have stopped."""
        for name, config in DAEMONS.items():
            if not self._is_process_running(name):
                if config['required']:
                    logger.warning(f"{name} is not running!")
                    self.restart_daemon(name)

    def get_status(self) -> Dict[str, dict]:
        """Get status of all daemons."""
        status = {}
        for name, config in DAEMONS.items():
            running = self._is_process_running(name)
            pid = self.processes.get(name)
            pid = pid.pid if pid and running else None

            restarts = len(self.restart_counts[name])

            status[name] = {
                'running': running,
                'pid': pid,
                'description': config['description'],
                'restarts_last_hour': restarts,
            }
        return status

    def print_status(self):
        """Print status table."""
        status = self.get_status()

        print("\n" + "=" * 60)
        print("DAEMON STATUS")
        print("=" * 60)

        for name, info in status.items():
            emoji = "OK" if info['running'] else "STOPPED"
            pid_str = f"PID: {info['pid']}" if info['pid'] else "Not running"
            restarts = info['restarts_last_hour']

            print(f"\n[{emoji}] {name}")
            print(f"     {info['description']}")
            print(f"     {pid_str}")
            if restarts > 0:
                print(f"     Restarts (last hour): {restarts}")

        print("\n" + "=" * 60)

    def run(self):
        """Main watchdog loop."""
        logger.info("=" * 50)
        logger.info("DAEMON WATCHDOG STARTED")
        logger.info("=" * 50)
        logger.info(f"Monitoring {len(DAEMONS)} daemons")
        logger.info(f"Check interval: {CHECK_INTERVAL}s")
        logger.info("Press Ctrl+C to stop")
        logger.info("=" * 50)

        # Initial start
        self.start_all()

        # Monitoring loop
        while self.running:
            try:
                time.sleep(CHECK_INTERVAL)
                self.check_and_restart()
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
                result = subprocess.run(
                    ['wmic', 'process', 'where', f"commandline like '%{script}%'", 'get', 'processid'],
                    capture_output=True,
                    text=True
                )
                # Check if any PIDs returned
                lines = [l.strip() for l in result.stdout.strip().split('\n') if l.strip() and l.strip() != 'ProcessId']
                status[name] = len(lines) > 0
            except Exception:
                status[name] = False
    else:
        for name, config in DAEMONS.items():
            script = config['script']
            try:
                result = subprocess.run(
                    ['pgrep', '-f', script],
                    capture_output=True
                )
                status[name] = result.returncode == 0
            except Exception:
                status[name] = False

    return status


def main():
    parser = argparse.ArgumentParser(description="Daemon Watchdog - Auto-restart for Trading Daemons")
    parser.add_argument('--status', action='store_true', help='Check daemon status')
    parser.add_argument('--stop-all', action='store_true', help='Stop all daemons')
    parser.add_argument('--start', type=str, help='Start specific daemon')
    parser.add_argument('--stop', type=str, help='Stop specific daemon')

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
                subprocess.run(
                    f'wmic process where "commandline like \'%{script}%\'" call terminate',
                    shell=True,
                    capture_output=True
                )
                print(f"Stopped: {name}")
        else:
            for name, config in DAEMONS.items():
                subprocess.run(['pkill', '-f', config['script']], capture_output=True)
                print(f"Stopped: {name}")

        print("All daemons stopped")
        return

    # Run watchdog
    watchdog = DaemonWatchdog()
    watchdog.run()


if __name__ == "__main__":
    main()
