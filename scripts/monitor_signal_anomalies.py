"""
Monitor Debug Logs for Signal Anomalies
=========================================

Monitors paper_trader_v3.log for suspicious signal patterns:
1. Low R:R ratios (<0.5)
2. Incorrect target multipliers (<2.0x ATR)
3. Cache mismatches
4. Excessive cache bypasses

Usage:
    python scripts/monitor_signal_anomalies.py [--tail N] [--alert]

Options:
    --tail N    Check last N lines (default: 500)
    --alert     Send Telegram alert if anomalies detected
"""

import re
import sys
from datetime import datetime
from pathlib import Path

from src.config import get_config

# Load configuration
_cfg = get_config()

# Pre-compiled regex patterns for performance (used in log parsing loop)
_RE_RR_VALUE = re.compile(r"DEBUG.*FINAL:.*RR=(\d+\.\d+)")
_RE_TARGET_MULT = re.compile(r"DEBUG.*FINAL:.*target=\$[\d.]+\s*\((\d+\.\d+)x\)")
_RE_SYMBOL = re.compile(r"(\w+[.-]\w+)")


class SignalAnomalyDetector:
    """Detects anomalies in signal generation logs."""

    # Thresholds for anomaly detection - loaded from config.yaml
    # Uses 'anomaly_detection' section if present, otherwise defaults
    _anomaly_cfg = _cfg._raw.get("anomaly_detection", {})
    MIN_HEALTHY_RR = _anomaly_cfg.get("min_healthy_rr", 0.8)  # Minimum acceptable R:R
    MIN_TARGET_MULT = _anomaly_cfg.get(
        "min_target_mult", 2.0
    )  # Minimum target distance (ATR multiplier)
    MAX_CACHE_BYPASS_PCT = _anomaly_cfg.get(
        "max_cache_bypass_pct", 30
    )  # Max % of cache bypasses acceptable

    def __init__(self, log_path: str = "logs/paper_trader_v3.log"):
        self.log_path = Path(log_path)
        self.anomalies: list[dict] = []

    def check_logs(self, tail_lines: int = 500) -> dict:
        """
        Check log file for anomalies.

        Args:
            tail_lines: Number of lines to check from end of file

        Returns:
            Dict with anomaly report
        """
        if not self.log_path.exists():
            return {"error": f"Log file not found: {self.log_path}"}

        # Read last N lines
        with open(self.log_path, encoding="utf-8") as f:
            lines = f.readlines()[-tail_lines:]

        # Parse logs
        rr_values = []
        target_mults = []
        cache_hits = 0
        cache_bypasses = 0
        cache_recalcs = 0
        suspicious_rr = []
        low_targets = []

        for line in lines:
            # Extract R:R from FINAL debug logs (using pre-compiled pattern)
            match = _RE_RR_VALUE.search(line)
            if match:
                rr = float(match.group(1))
                rr_values.append(rr)
                if rr < self.MIN_HEALTHY_RR:
                    symbol_match = _RE_SYMBOL.search(line)
                    symbol = symbol_match.group(1) if symbol_match else "UNKNOWN"
                    suspicious_rr.append((symbol, rr))

            # Extract target multipliers (using pre-compiled pattern)
            match = _RE_TARGET_MULT.search(line)
            if match:
                target_mult = float(match.group(1))
                target_mults.append(target_mult)
                if target_mult < self.MIN_TARGET_MULT:
                    symbol_match = _RE_SYMBOL.search(line)
                    symbol = symbol_match.group(1) if symbol_match else "UNKNOWN"
                    low_targets.append((symbol, target_mult))

            # Count cache operations
            if "[SIGNAL_CACHE_HIT]" in line:
                cache_hits += 1
            if "[CACHE_BYPASS]" in line:
                cache_bypasses += 1
            if "[CACHE_RECALC]" in line:
                cache_recalcs += 1

        # Calculate statistics
        total_cache_ops = cache_hits + cache_bypasses
        bypass_pct = (
            (cache_bypasses / total_cache_ops * 100) if total_cache_ops > 0 else 0
        )

        report = {
            "timestamp": datetime.now().isoformat(),
            "lines_checked": len(lines),
            "statistics": {
                "rr_avg": sum(rr_values) / len(rr_values) if rr_values else 0,
                "rr_min": min(rr_values) if rr_values else 0,
                "rr_max": max(rr_values) if rr_values else 0,
                "target_mult_avg": sum(target_mults) / len(target_mults)
                if target_mults
                else 0,
                "cache_hits": cache_hits,
                "cache_bypasses": cache_bypasses,
                "cache_recalcs": cache_recalcs,
                "bypass_pct": bypass_pct,
            },
            "anomalies": {
                "suspicious_rr": suspicious_rr[:10],  # Top 10
                "low_target_mults": low_targets[:10],
                "high_bypass_rate": bypass_pct > self.MAX_CACHE_BYPASS_PCT,
            },
            "health": "HEALTHY",
        }

        # Determine health status
        anomaly_count = len(suspicious_rr) + len(low_targets)
        if anomaly_count > 5 or bypass_pct > self.MAX_CACHE_BYPASS_PCT:
            report["health"] = "WARNING"
        if anomaly_count > 20 or bypass_pct > 60:
            report["health"] = "CRITICAL"

        return report

    def format_report(self, report: dict) -> str:
        """Format report as human-readable text."""
        if "error" in report:
            return f"[ERROR] {report['error']}"

        health_emoji = {"HEALTHY": "[OK]", "WARNING": "[WARN]", "CRITICAL": "[CRIT]"}
        emoji = health_emoji.get(report["health"], "[?]")

        stats = report["statistics"]
        anomalies = report["anomalies"]

        lines = [
            f"{emoji} SIGNAL ANOMALY REPORT - {report['health']}",
            "=" * 60,
            f"Checked: {report['lines_checked']} log lines",
            f"Timestamp: {report['timestamp']}",
            "",
            "STATISTICS:",
            f"  R:R ratios: avg={stats['rr_avg']:.2f}, min={stats['rr_min']:.2f}, max={stats['rr_max']:.2f}",
            f"  Target mults: avg={stats['target_mult_avg']:.2f}x ATR",
            f"  Cache: {stats['cache_hits']} hits, {stats['cache_bypasses']} bypasses ({stats['bypass_pct']:.1f}%)",
            f"  Cache recalcs: {stats['cache_recalcs']}",
            "",
        ]

        if anomalies["suspicious_rr"]:
            lines.append(f"[!] SUSPICIOUS R:R (<{self.MIN_HEALTHY_RR}):")
            for symbol, rr in anomalies["suspicious_rr"]:
                lines.append(f"  {symbol}: {rr:.3f}")
            lines.append("")

        if anomalies["low_target_mults"]:
            lines.append(f"[!] LOW TARGET MULTIPLIERS (<{self.MIN_TARGET_MULT}x ATR):")
            for symbol, mult in anomalies["low_target_mults"]:
                lines.append(f"  {symbol}: {mult:.2f}x")
            lines.append("")

        if anomalies["high_bypass_rate"]:
            lines.append(f"[!] HIGH CACHE BYPASS RATE: {stats['bypass_pct']:.1f}%")
            lines.append(f"  (threshold: {self.MAX_CACHE_BYPASS_PCT}%)")
            lines.append("")

        if report["health"] == "HEALTHY":
            lines.append("[OK] No anomalies detected. Signals are healthy.")

        return "\n".join(lines)


def main():
    """Main entry point."""
    import argparse

    parser = argparse.ArgumentParser(description="Monitor signal anomalies in logs")
    parser.add_argument(
        "--tail", type=int, default=500, help="Number of log lines to check"
    )
    parser.add_argument(
        "--alert", action="store_true", help="Send Telegram alert if anomalies found"
    )
    args = parser.parse_args()

    detector = SignalAnomalyDetector()
    report = detector.check_logs(tail_lines=args.tail)

    print(detector.format_report(report))

    # Send alert if requested and health is not healthy
    if args.alert and report.get("health") != "HEALTHY":
        try:
            from src.telegram.bot import send_alert

            message = f"🚨 Signal Anomaly Alert\n\n{detector.format_report(report)}"
            send_alert(message)
            print("\n📱 Telegram alert sent")
        except Exception as e:
            print(f"\n❌ Failed to send Telegram alert: {e}")

    # Exit code based on health
    if report.get("health") == "CRITICAL":
        sys.exit(2)
    elif report.get("health") == "WARNING":
        sys.exit(1)
    sys.exit(0)


if __name__ == "__main__":
    main()
