#!/usr/bin/env python3
"""
System Health Monitor
=====================
Comprehensive health check for all trading system components.
Run daily or before trading sessions to ensure everything works.

Checks:
- Database connections and integrity
- Data feeds (Yahoo, IBKR if configured)
- Disk space and log file sizes
- API connectivity (Telegram)
- Signal generation pipeline
- Paper trading system
- Configuration validity

Usage:
    python system_health.py              # Full health check
    python system_health.py --quick      # Quick essential checks only
    python system_health.py --fix        # Attempt to fix issues
    python system_health.py --json       # Output as JSON
    python system_health.py --notify     # Send report to Telegram
"""

import argparse
import json
import os
import sqlite3
import sys
import time
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from enum import Enum
from pathlib import Path
from typing import Dict, List, Optional, Any, Tuple

try:
    import requests
    REQUESTS_AVAILABLE = True
except ImportError:
    REQUESTS_AVAILABLE = False

try:
    import yfinance as yf
    YFINANCE_AVAILABLE = True
except ImportError:
    YFINANCE_AVAILABLE = False

try:
    import yaml
    YAML_AVAILABLE = True
except ImportError:
    YAML_AVAILABLE = False


class HealthStatus(Enum):
    HEALTHY = "HEALTHY"
    WARNING = "WARNING"
    CRITICAL = "CRITICAL"
    UNKNOWN = "UNKNOWN"


@dataclass
class HealthCheck:
    """Result of a health check."""
    component: str
    status: HealthStatus
    message: str
    details: Dict[str, Any] = field(default_factory=dict)
    fix_available: bool = False
    fix_command: Optional[str] = None


class SystemHealthMonitor:
    """Monitors health of all trading system components."""

    def __init__(self, project_dir: Optional[Path] = None):
        self.project_dir = project_dir or Path(__file__).parent
        self.data_dir = self.project_dir / "data"
        self.logs_dir = self.project_dir / "logs"
        self.config_dir = self.project_dir / "config"

        self.checks: List[HealthCheck] = []

    def check_all(self, quick: bool = False) -> List[HealthCheck]:
        """Run all health checks."""
        self.checks = []

        # Essential checks (always run)
        self.check_directories()
        self.check_databases()
        self.check_data_feed()

        if not quick:
            # Full checks
            self.check_disk_space()
            self.check_log_files()
            self.check_telegram()
            self.check_configuration()
            self.check_signal_pipeline()
            self.check_paper_trading()
            self.check_ibkr_connection()
            self.check_recent_activity()

        return self.checks

    def check_directories(self):
        """Check required directories exist."""
        required_dirs = [
            (self.data_dir, "Data directory"),
            (self.logs_dir, "Logs directory"),
        ]

        for dir_path, name in required_dirs:
            if dir_path.exists():
                self.checks.append(HealthCheck(
                    component=name,
                    status=HealthStatus.HEALTHY,
                    message=f"{name} exists",
                    details={"path": str(dir_path)}
                ))
            else:
                self.checks.append(HealthCheck(
                    component=name,
                    status=HealthStatus.WARNING,
                    message=f"{name} missing, will be created",
                    details={"path": str(dir_path)},
                    fix_available=True,
                    fix_command=f"mkdir -p {dir_path}"
                ))

    def check_databases(self):
        """Check database files and integrity."""
        databases = [
            (self.data_dir / "signals.db", "Signals Database", ["signals", "daemon_status"]),
            (self.data_dir / "paper_trading.db", "Paper Trading Database", ["positions", "portfolio_state"]),
        ]

        for db_path, name, expected_tables in databases:
            if not db_path.exists():
                self.checks.append(HealthCheck(
                    component=name,
                    status=HealthStatus.WARNING,
                    message=f"{name} not found (will be created on first use)",
                    details={"path": str(db_path)}
                ))
                continue

            try:
                with sqlite3.connect(db_path) as conn:
                    # Check tables exist
                    cursor = conn.execute(
                        "SELECT name FROM sqlite_master WHERE type='table'"
                    )
                    tables = [row[0] for row in cursor.fetchall()]

                    missing = [t for t in expected_tables if t not in tables]

                    if missing:
                        self.checks.append(HealthCheck(
                            component=name,
                            status=HealthStatus.WARNING,
                            message=f"Missing tables: {', '.join(missing)}",
                            details={"path": str(db_path), "tables": tables}
                        ))
                    else:
                        # Check integrity
                        cursor = conn.execute("PRAGMA integrity_check")
                        result = cursor.fetchone()[0]

                        if result == "ok":
                            # Get row counts
                            counts = {}
                            for table in expected_tables:
                                if table in tables:
                                    cursor = conn.execute(f"SELECT COUNT(*) FROM {table}")
                                    counts[table] = cursor.fetchone()[0]

                            self.checks.append(HealthCheck(
                                component=name,
                                status=HealthStatus.HEALTHY,
                                message="Database healthy",
                                details={"path": str(db_path), "row_counts": counts}
                            ))
                        else:
                            self.checks.append(HealthCheck(
                                component=name,
                                status=HealthStatus.CRITICAL,
                                message=f"Database corruption detected: {result}",
                                details={"path": str(db_path)}
                            ))

            except Exception as e:
                self.checks.append(HealthCheck(
                    component=name,
                    status=HealthStatus.CRITICAL,
                    message=f"Database error: {str(e)}",
                    details={"path": str(db_path)}
                ))

    def check_data_feed(self):
        """Check Yahoo Finance data feed."""
        if not YFINANCE_AVAILABLE:
            self.checks.append(HealthCheck(
                component="Yahoo Finance",
                status=HealthStatus.CRITICAL,
                message="yfinance not installed",
                fix_available=True,
                fix_command="pip install yfinance"
            ))
            return

        try:
            start_time = time.time()
            ticker = yf.Ticker("SPY")
            data = ticker.history(period='1d')
            elapsed = time.time() - start_time

            if data.empty:
                self.checks.append(HealthCheck(
                    component="Yahoo Finance",
                    status=HealthStatus.WARNING,
                    message="No data returned (market may be closed)",
                    details={"response_time": f"{elapsed:.2f}s"}
                ))
            else:
                last_price = data['Close'].iloc[-1]
                last_time = data.index[-1]

                self.checks.append(HealthCheck(
                    component="Yahoo Finance",
                    status=HealthStatus.HEALTHY,
                    message=f"Data feed working (SPY: ${last_price:.2f})",
                    details={
                        "response_time": f"{elapsed:.2f}s",
                        "last_price": last_price,
                        "last_time": str(last_time)
                    }
                ))

        except Exception as e:
            self.checks.append(HealthCheck(
                component="Yahoo Finance",
                status=HealthStatus.CRITICAL,
                message=f"Data feed error: {str(e)}"
            ))

    def check_disk_space(self):
        """Check available disk space."""
        try:
            import shutil
            total, used, free = shutil.disk_usage(self.project_dir)

            free_gb = free / (1024**3)
            used_pct = (used / total) * 100

            if free_gb < 1:
                status = HealthStatus.CRITICAL
                message = f"Very low disk space: {free_gb:.1f}GB free"
            elif free_gb < 5:
                status = HealthStatus.WARNING
                message = f"Low disk space: {free_gb:.1f}GB free"
            else:
                status = HealthStatus.HEALTHY
                message = f"Disk space OK: {free_gb:.1f}GB free"

            self.checks.append(HealthCheck(
                component="Disk Space",
                status=status,
                message=message,
                details={
                    "free_gb": round(free_gb, 2),
                    "used_percent": round(used_pct, 1)
                }
            ))

        except Exception as e:
            self.checks.append(HealthCheck(
                component="Disk Space",
                status=HealthStatus.UNKNOWN,
                message=f"Could not check disk space: {str(e)}"
            ))

    def check_log_files(self):
        """Check log file sizes and rotation needs."""
        if not self.logs_dir.exists():
            return

        log_files = list(self.logs_dir.glob("*.log"))
        total_size = 0
        large_files = []

        for log_file in log_files:
            size = log_file.stat().st_size
            total_size += size
            size_mb = size / (1024**2)

            if size_mb > 100:
                large_files.append((log_file.name, size_mb))

        total_mb = total_size / (1024**2)

        if large_files:
            status = HealthStatus.WARNING
            message = f"Large log files detected ({len(large_files)} files >100MB)"
        else:
            status = HealthStatus.HEALTHY
            message = f"Log files OK ({len(log_files)} files, {total_mb:.1f}MB total)"

        self.checks.append(HealthCheck(
            component="Log Files",
            status=status,
            message=message,
            details={
                "total_files": len(log_files),
                "total_mb": round(total_mb, 1),
                "large_files": large_files
            },
            fix_available=bool(large_files),
            fix_command="truncate -s 0 logs/*.log" if large_files else None
        ))

    def check_telegram(self):
        """Check Telegram notification setup."""
        token = os.environ.get('TELEGRAM_BOT_TOKEN')
        chat_id = os.environ.get('TELEGRAM_CHAT_ID')

        if not token or not chat_id:
            self.checks.append(HealthCheck(
                component="Telegram",
                status=HealthStatus.WARNING,
                message="Telegram not configured (notifications disabled)",
                details={
                    "token_set": bool(token),
                    "chat_id_set": bool(chat_id)
                }
            ))
            return

        if not REQUESTS_AVAILABLE:
            self.checks.append(HealthCheck(
                component="Telegram",
                status=HealthStatus.WARNING,
                message="requests library not installed",
                fix_available=True,
                fix_command="pip install requests"
            ))
            return

        try:
            url = f"https://api.telegram.org/bot{token}/getMe"
            response = requests.get(url, timeout=10)

            if response.status_code == 200:
                data = response.json()
                if data.get('ok'):
                    bot_name = data['result'].get('username', 'unknown')
                    self.checks.append(HealthCheck(
                        component="Telegram",
                        status=HealthStatus.HEALTHY,
                        message=f"Telegram bot connected (@{bot_name})",
                        details={"bot_username": bot_name}
                    ))
                else:
                    self.checks.append(HealthCheck(
                        component="Telegram",
                        status=HealthStatus.CRITICAL,
                        message="Invalid bot token",
                        details={"error": data.get('description')}
                    ))
            else:
                self.checks.append(HealthCheck(
                    component="Telegram",
                    status=HealthStatus.CRITICAL,
                    message=f"Telegram API error: {response.status_code}"
                ))

        except Exception as e:
            self.checks.append(HealthCheck(
                component="Telegram",
                status=HealthStatus.WARNING,
                message=f"Could not reach Telegram: {str(e)}"
            ))

    def check_configuration(self):
        """Check trading configuration."""
        config_file = self.config_dir / "trading_config.yaml"

        if not config_file.exists():
            self.checks.append(HealthCheck(
                component="Configuration",
                status=HealthStatus.WARNING,
                message="trading_config.yaml not found (using defaults)"
            ))
            return

        if not YAML_AVAILABLE:
            self.checks.append(HealthCheck(
                component="Configuration",
                status=HealthStatus.WARNING,
                message="PyYAML not installed, cannot validate config",
                fix_available=True,
                fix_command="pip install pyyaml"
            ))
            return

        try:
            with open(config_file) as f:
                config = yaml.safe_load(f)

            # Validate critical settings
            issues = []

            risk = config.get('risk_management', {})
            if risk.get('max_position_pct', 0) > 30:
                issues.append("max_position_pct > 30% is risky")
            if risk.get('max_daily_loss_pct', 0) > 10:
                issues.append("max_daily_loss_pct > 10% is dangerous")

            if issues:
                self.checks.append(HealthCheck(
                    component="Configuration",
                    status=HealthStatus.WARNING,
                    message=f"Configuration concerns: {'; '.join(issues)}",
                    details={"issues": issues}
                ))
            else:
                self.checks.append(HealthCheck(
                    component="Configuration",
                    status=HealthStatus.HEALTHY,
                    message="Configuration valid"
                ))

        except Exception as e:
            self.checks.append(HealthCheck(
                component="Configuration",
                status=HealthStatus.CRITICAL,
                message=f"Configuration error: {str(e)}"
            ))

    def check_signal_pipeline(self):
        """Check signal generation pipeline."""
        try:
            # Try to import core modules
            from src.signals.unified_scorer import UnifiedSignalScorer
            from src.market_data.live_fetcher import LiveMarketFetcher

            # Quick signal generation test
            fetcher = LiveMarketFetcher()
            data = fetcher.fetch("SPY", interval='5m', period='5d')

            if data is None or data.empty:
                self.checks.append(HealthCheck(
                    component="Signal Pipeline",
                    status=HealthStatus.WARNING,
                    message="No data fetched for signal test"
                ))
                return

            scorer = UnifiedSignalScorer()
            signal = scorer.score(data)

            self.checks.append(HealthCheck(
                component="Signal Pipeline",
                status=HealthStatus.HEALTHY,
                message=f"Signal generation working (SPY score: {signal.score:+.0f})",
                details={
                    "test_symbol": "SPY",
                    "score": signal.score,
                    "direction": signal.direction
                }
            ))

        except ImportError as e:
            self.checks.append(HealthCheck(
                component="Signal Pipeline",
                status=HealthStatus.CRITICAL,
                message=f"Missing module: {str(e)}"
            ))
        except Exception as e:
            self.checks.append(HealthCheck(
                component="Signal Pipeline",
                status=HealthStatus.CRITICAL,
                message=f"Signal pipeline error: {str(e)}"
            ))

    def check_paper_trading(self):
        """Check paper trading system."""
        try:
            from src.paper_trading.portfolio import PaperPortfolio

            portfolio = PaperPortfolio()
            status = portfolio.get_status()

            self.checks.append(HealthCheck(
                component="Paper Trading",
                status=HealthStatus.HEALTHY,
                message=f"Paper trading OK (Equity: ${status['equity']:,.2f})",
                details={
                    "equity": status['equity'],
                    "cash": status['cash'],
                    "positions": status['positions']
                }
            ))

        except ImportError as e:
            self.checks.append(HealthCheck(
                component="Paper Trading",
                status=HealthStatus.WARNING,
                message=f"Paper trading module not available: {str(e)}"
            ))
        except Exception as e:
            self.checks.append(HealthCheck(
                component="Paper Trading",
                status=HealthStatus.WARNING,
                message=f"Paper trading error: {str(e)}"
            ))

    def check_ibkr_connection(self):
        """Check IBKR connection if configured."""
        ib_host = os.environ.get('IB_HOST', '127.0.0.1')
        ib_port = int(os.environ.get('IB_PORT', '7497'))

        try:
            import socket
            sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
            sock.settimeout(2)
            result = sock.connect_ex((ib_host, ib_port))
            sock.close()

            if result == 0:
                self.checks.append(HealthCheck(
                    component="IBKR Connection",
                    status=HealthStatus.HEALTHY,
                    message=f"IBKR TWS/Gateway reachable at {ib_host}:{ib_port}",
                    details={"host": ib_host, "port": ib_port}
                ))
            else:
                self.checks.append(HealthCheck(
                    component="IBKR Connection",
                    status=HealthStatus.WARNING,
                    message=f"IBKR not running (using Yahoo fallback)",
                    details={"host": ib_host, "port": ib_port}
                ))

        except Exception as e:
            self.checks.append(HealthCheck(
                component="IBKR Connection",
                status=HealthStatus.WARNING,
                message=f"IBKR check failed: {str(e)}"
            ))

    def check_recent_activity(self):
        """Check for recent trading activity."""
        signals_db = self.data_dir / "signals.db"

        if not signals_db.exists():
            return

        try:
            with sqlite3.connect(signals_db) as conn:
                # Check for signals in last 24 hours
                cursor = conn.execute("""
                    SELECT COUNT(*) FROM signals
                    WHERE timestamp > datetime('now', '-24 hours')
                """)
                recent_signals = cursor.fetchone()[0]

                # Check daemon status
                cursor = conn.execute("""
                    SELECT last_check FROM daemon_status
                    ORDER BY last_check DESC LIMIT 1
                """)
                row = cursor.fetchone()

                if row:
                    last_check = datetime.fromisoformat(row[0])
                    age = datetime.now() - last_check
                    age_minutes = age.total_seconds() / 60

                    if age_minutes > 30:
                        status = HealthStatus.WARNING
                        message = f"Daemon inactive for {age_minutes:.0f} minutes"
                    else:
                        status = HealthStatus.HEALTHY
                        message = f"Daemon active ({recent_signals} signals in 24h)"

                    self.checks.append(HealthCheck(
                        component="Trading Activity",
                        status=status,
                        message=message,
                        details={
                            "recent_signals": recent_signals,
                            "last_check": str(last_check),
                            "minutes_ago": round(age_minutes, 1)
                        }
                    ))
                else:
                    self.checks.append(HealthCheck(
                        component="Trading Activity",
                        status=HealthStatus.WARNING,
                        message="Daemon has never run"
                    ))

        except Exception as e:
            self.checks.append(HealthCheck(
                component="Trading Activity",
                status=HealthStatus.UNKNOWN,
                message=f"Could not check activity: {str(e)}"
            ))

    def get_overall_status(self) -> HealthStatus:
        """Get overall system status."""
        if any(c.status == HealthStatus.CRITICAL for c in self.checks):
            return HealthStatus.CRITICAL
        if any(c.status == HealthStatus.WARNING for c in self.checks):
            return HealthStatus.WARNING
        return HealthStatus.HEALTHY

    def apply_fixes(self) -> List[str]:
        """Apply available fixes."""
        fixed = []

        for check in self.checks:
            if check.fix_available and check.fix_command:
                try:
                    # Only auto-fix directory creation
                    if check.fix_command.startswith("mkdir"):
                        os.makedirs(check.fix_command.split()[-1], exist_ok=True)
                        fixed.append(f"Created {check.component}")
                except Exception as e:
                    print(f"Failed to fix {check.component}: {e}")

        return fixed

    def print_report(self):
        """Print health check report."""
        overall = self.get_overall_status()

        print("\n" + "=" * 70)
        print("  SYSTEM HEALTH CHECK")
        print(f"  {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")
        print("=" * 70)

        # Overall status
        status_icons = {
            HealthStatus.HEALTHY: "[OK]",
            HealthStatus.WARNING: "[!!]",
            HealthStatus.CRITICAL: "[XX]",
            HealthStatus.UNKNOWN: "[??]"
        }

        print(f"\n  Overall Status: {status_icons[overall]} {overall.value}")

        # Group by status
        critical = [c for c in self.checks if c.status == HealthStatus.CRITICAL]
        warning = [c for c in self.checks if c.status == HealthStatus.WARNING]
        healthy = [c for c in self.checks if c.status == HealthStatus.HEALTHY]
        unknown = [c for c in self.checks if c.status == HealthStatus.UNKNOWN]

        if critical:
            print("\n  CRITICAL ISSUES:")
            print("-" * 70)
            for c in critical:
                print(f"  [XX] {c.component}: {c.message}")
                if c.fix_command:
                    print(f"       Fix: {c.fix_command}")

        if warning:
            print("\n  WARNINGS:")
            print("-" * 70)
            for c in warning:
                print(f"  [!!] {c.component}: {c.message}")
                if c.fix_command:
                    print(f"       Fix: {c.fix_command}")

        print("\n  HEALTHY COMPONENTS:")
        print("-" * 70)
        for c in healthy:
            print(f"  [OK] {c.component}: {c.message}")

        if unknown:
            print("\n  UNKNOWN:")
            print("-" * 70)
            for c in unknown:
                print(f"  [??] {c.component}: {c.message}")

        # Summary
        print("\n" + "-" * 70)
        print(f"  Summary: {len(healthy)} healthy, {len(warning)} warnings, "
              f"{len(critical)} critical, {len(unknown)} unknown")

        # Recommendations
        if critical or warning:
            print("\n  RECOMMENDATIONS:")
            if critical:
                print("  - Address critical issues before trading")
            if warning:
                print("  - Review warnings when convenient")
            fixable = [c for c in self.checks if c.fix_available]
            if fixable:
                print(f"  - Run with --fix to auto-fix {len(fixable)} issues")

        print("=" * 70)

    def to_json(self) -> str:
        """Convert report to JSON."""
        return json.dumps({
            'timestamp': datetime.now().isoformat(),
            'overall_status': self.get_overall_status().value,
            'checks': [
                {
                    'component': c.component,
                    'status': c.status.value,
                    'message': c.message,
                    'details': c.details,
                    'fix_available': c.fix_available,
                    'fix_command': c.fix_command
                }
                for c in self.checks
            ]
        }, indent=2)

    def send_telegram_report(self) -> bool:
        """Send health report to Telegram."""
        token = os.environ.get('TELEGRAM_BOT_TOKEN')
        chat_id = os.environ.get('TELEGRAM_CHAT_ID')

        if not token or not chat_id or not REQUESTS_AVAILABLE:
            return False

        overall = self.get_overall_status()

        # Build message
        icons = {
            HealthStatus.HEALTHY: "",
            HealthStatus.WARNING: "",
            HealthStatus.CRITICAL: "",
            HealthStatus.UNKNOWN: ""
        }

        lines = [
            f"{icons[overall]} *System Health: {overall.value}*",
            f"_{datetime.now().strftime('%Y-%m-%d %H:%M')}_",
            ""
        ]

        critical = [c for c in self.checks if c.status == HealthStatus.CRITICAL]
        warning = [c for c in self.checks if c.status == HealthStatus.WARNING]

        if critical:
            lines.append("*Critical Issues:*")
            for c in critical:
                lines.append(f"  {c.component}: {c.message}")
            lines.append("")

        if warning:
            lines.append("*Warnings:*")
            for c in warning:
                lines.append(f"  {c.component}: {c.message}")
            lines.append("")

        healthy = [c for c in self.checks if c.status == HealthStatus.HEALTHY]
        lines.append(f"_{len(healthy)} components healthy_")

        message = "\n".join(lines)

        try:
            url = f"https://api.telegram.org/bot{token}/sendMessage"
            response = requests.post(url, json={
                'chat_id': chat_id,
                'text': message,
                'parse_mode': 'Markdown'
            }, timeout=10)
            return response.status_code == 200
        except Exception:
            return False


def main():
    parser = argparse.ArgumentParser(description='System health check')
    parser.add_argument('--quick', '-q', action='store_true',
                        help='Quick essential checks only')
    parser.add_argument('--fix', '-f', action='store_true',
                        help='Attempt to fix issues')
    parser.add_argument('--json', '-j', action='store_true',
                        help='Output as JSON')
    parser.add_argument('--notify', '-n', action='store_true',
                        help='Send report to Telegram')
    parser.add_argument('--exit-code', '-e', action='store_true',
                        help='Return non-zero exit code on issues')

    args = parser.parse_args()

    monitor = SystemHealthMonitor()
    monitor.check_all(quick=args.quick)

    if args.fix:
        fixed = monitor.apply_fixes()
        if fixed:
            print(f"Fixed: {', '.join(fixed)}")
            # Re-run checks after fixes
            monitor.check_all(quick=args.quick)

    if args.json:
        print(monitor.to_json())
    else:
        monitor.print_report()

    if args.notify:
        if monitor.send_telegram_report():
            print("\n  Telegram notification sent")
        else:
            print("\n  Failed to send Telegram notification")

    if args.exit_code:
        overall = monitor.get_overall_status()
        if overall == HealthStatus.CRITICAL:
            sys.exit(2)
        elif overall == HealthStatus.WARNING:
            sys.exit(1)
        sys.exit(0)


if __name__ == '__main__':
    main()
