"""
Background monitoring script: 20 iterations, 30-min intervals.
Checks all logs for ERRORS/WARNINGS and tracks IB CARVER + paper trader positions.
Output: data/monitor_loop_report.log
"""

import json
import sys
import time
from datetime import UTC, datetime
from pathlib import Path

BASE = Path(__file__).resolve().parent.parent
REPORT = BASE / "data" / "monitor_loop_report.log"
LOGS = {
    "ib_live": BASE / "logs" / "ib_live_v4.log",
    "ib_stderr": BASE / "logs" / "ib_live_v4_stderr.log",
    "paper": BASE / "logs" / "paper_trader_v4.log",
    "paper_stderr": BASE / "logs" / "paper_trader_v4_stderr.log",
    "telegram": BASE / "logs" / "telegram_daemon.log",
    "dashboard_stderr": BASE / "logs" / "dashboard_stderr.log",
}
IB_STATE = BASE / "data" / "ib_live_v4.json"
PAPER_STATE = BASE / "data" / "paper_trading_v4.json"
HEARTBEATS = {
    "paper_v4": BASE / "data" / "heartbeat_v4.json",
    "ib_live": BASE / "data" / "heartbeat_ib_live_v4.json",
    "telegram": BASE / "data" / "heartbeat_telegram.json",
    "dashboard": BASE / "data" / "heartbeat_dashboard.json",
}

ITERATIONS = 20
INTERVAL_SEC = 30 * 60  # 30 minutes

# Filter out known noise
NOISE_PATTERNS = [
    "pytest-of-",  # test artifacts in telegram log
    "Verbindung zum",  # IB connection OK messages (German)
    "Market data farm",  # IB connection OK messages (English)
]


def log(msg: str) -> None:
    ts = datetime.now(tz=UTC).strftime("%Y-%m-%d %H:%M:%S UTC")
    line = f"[{ts}] {msg}"
    try:
        print(line, flush=True)
    except UnicodeEncodeError:
        print(line.encode("ascii", errors="replace").decode("ascii"), flush=True)
    with open(REPORT, "a", encoding="utf-8") as f:
        f.write(line + "\n")


def read_log_tail(path: Path, last_size: int) -> tuple[list[str], int]:
    """Read new lines since last_size. Returns (new_lines, current_size)."""
    if not path.exists():
        return [], 0
    current_size = path.stat().st_size
    if current_size <= last_size:
        return [], current_size
    try:
        with open(path, encoding="utf-8", errors="replace") as f:
            f.seek(last_size)
            new_content = f.read()
        return new_content.splitlines(), current_size
    except Exception as e:
        return [f"[READ_ERROR] {e}"], current_size


def filter_errors_warnings(lines: list[str]) -> list[str]:
    """Extract ERROR/WARNING/CRITICAL lines, filtering noise."""
    results = []
    for line in lines:
        upper = line.upper()
        if any(kw in upper for kw in ["ERROR", "WARNING", "CRITICAL"]):
            if not any(noise in line for noise in NOISE_PATTERNS):
                results.append(line.strip())
    return results


def get_ib_positions() -> dict:
    """Read IB CARVER positions summary."""
    try:
        with open(IB_STATE, encoding="utf-8") as f:
            data = json.load(f)
        positions = data.get("positions", {})
        result = {}
        for sym, pdata in positions.items():
            pos = pdata.get("position", {})
            result[sym] = {
                "direction": pos.get("direction", "?"),
                "entry": pos.get("entry_price", 0),
                "current": pos.get("current_price", 0),
                "shares": pos.get("shares", 0),
                "stop": pos.get("stop_loss", 0),
                "target": pos.get("target", 0),
                "state": pdata.get("orders", {}).get("state", "?"),
            }
        return {
            "portfolio": data.get("portfolio", "?"),
            "equity": data.get("equity", 0),
            "cash": data.get("cash", 0),
            "positions": result,
            "trade_count": len(data.get("trades", [])),
        }
    except Exception as e:
        return {"error": str(e)}


def get_paper_positions() -> dict:
    """Read paper trader positions summary."""
    try:
        with open(PAPER_STATE, encoding="utf-8") as f:
            data = json.load(f)
        result = {}
        for pf_name, pf in data.get("portfolios", {}).items():
            positions = pf.get("position_details", pf.get("positions", []))
            pos_list = []
            for p in positions:
                pos_list.append(
                    {
                        "symbol": p.get("symbol", "?"),
                        "direction": p.get("direction", "?"),
                        "entry": p.get("entry_price", 0),
                        "current": p.get("current_price", 0),
                    }
                )
            result[pf_name] = {
                "equity": pf.get("equity", 0),
                "cash": pf.get("cash", 0),
                "positions": pos_list,
                "trade_count": len(pf.get("trades_history", pf.get("trades", []))),
            }
        return result
    except Exception as e:
        return {"error": str(e)}


def check_heartbeats() -> dict:
    """Check daemon heartbeats for staleness."""
    now = datetime.now(tz=UTC)
    result = {}
    for name, path in HEARTBEATS.items():
        try:
            if not path.exists():
                result[name] = "MISSING"
                continue
            with open(path, encoding="utf-8") as f:
                data = json.load(f)
            ts_str = data.get("timestamp") or data.get("last_heartbeat", "")
            if ts_str:
                ts = datetime.fromisoformat(ts_str)
                age_sec = (now - ts).total_seconds()
                if age_sec > 600:  # 10 min stale
                    result[name] = f"STALE ({age_sec / 60:.0f}min)"
                else:
                    result[name] = f"OK ({age_sec:.0f}s ago)"
            else:
                result[name] = "NO_TIMESTAMP"
        except Exception as e:
            result[name] = f"ERROR: {e}"
    return result


def main():
    log("=" * 60)
    log(f"MONITOR LOOP START: {ITERATIONS} iterations, {INTERVAL_SEC // 60}min interval")
    log(
        f"Total runtime: ~{ITERATIONS * INTERVAL_SEC // 3600}h {(ITERATIONS * INTERVAL_SEC % 3600) // 60}m"
    )
    log(f"Report: {REPORT}")
    log("=" * 60)

    # Initialize log file sizes
    log_sizes: dict[str, int] = {}
    for name, path in LOGS.items():
        log_sizes[name] = path.stat().st_size if path.exists() else 0

    # Track previous state for change detection
    prev_ib = get_ib_positions()
    prev_paper = get_paper_positions()

    for i in range(ITERATIONS):
        log("\n" + "-" * 60)
        log(f"CHECK #{i + 1}/{ITERATIONS}")
        log("-" * 60)

        # 1. Check heartbeats
        heartbeats = check_heartbeats()
        log(f"HEARTBEATS: {heartbeats}")

        # 2. Scan logs for new errors/warnings
        total_issues = 0
        for name, path in LOGS.items():
            new_lines, new_size = read_log_tail(path, log_sizes[name])
            log_sizes[name] = new_size
            issues = filter_errors_warnings(new_lines)
            if issues:
                total_issues += len(issues)
                log(f"  [{name}] {len(issues)} new issues:")
                for issue in issues[-10:]:  # Last 10 per log
                    log(f"    {issue[:200]}")
                if len(issues) > 10:
                    log(f"    ... and {len(issues) - 10} more")
        if total_issues == 0:
            log("  LOGS: No new errors/warnings")

        # 3. Check IB CARVER positions
        cur_ib = get_ib_positions()
        if "error" not in cur_ib:
            ib_pos = cur_ib["positions"]
            prev_ib_pos = prev_ib.get("positions", {}) if "error" not in prev_ib else {}

            # Detect new entries
            new_entries = set(ib_pos.keys()) - set(prev_ib_pos.keys())
            closed = set(prev_ib_pos.keys()) - set(ib_pos.keys())

            log(
                f"  IB CARVER: equity=${cur_ib['equity']:,.2f} cash=${cur_ib['cash']:,.2f} "
                f"positions={len(ib_pos)} trades={cur_ib['trade_count']}"
            )
            for sym, p in ib_pos.items():
                pnl_pct = ((p["current"] - p["entry"]) / p["entry"] * 100) if p["entry"] else 0
                if p["direction"] == "short":
                    pnl_pct = -pnl_pct
                marker = " ** NEW **" if sym in new_entries else ""
                log(
                    f"    {sym}: {p['direction']} @ {p['entry']:.2f} -> {p['current']:.2f} "
                    f"({pnl_pct:+.2f}%) stop={p['stop']:.2f} [{p['state']}]{marker}"
                )
            for sym in closed:
                log(
                    f"    {sym}: ** CLOSED ** (was {prev_ib_pos[sym]['direction']} @ {prev_ib_pos[sym]['entry']:.2f})"
                )
            if not ib_pos and not closed:
                log("    (no positions)")
        else:
            log(f"  IB CARVER: ERROR reading state - {cur_ib['error']}")

        # 4. Check paper trader positions
        cur_paper = get_paper_positions()
        if "error" not in cur_paper:
            for pf_name, pf in cur_paper.items():
                prev_pf = prev_paper.get(pf_name, {}) if "error" not in prev_paper else {}
                prev_syms = {p["symbol"] for p in prev_pf.get("positions", [])}
                cur_syms = {p["symbol"] for p in pf["positions"]}
                new_syms = cur_syms - prev_syms
                closed_syms = prev_syms - cur_syms

                if pf["positions"] or new_syms or closed_syms:
                    log(
                        f"  PAPER {pf_name.upper()}: equity=${pf['equity']:,.2f} "
                        f"positions={len(pf['positions'])} trades={pf['trade_count']}"
                    )
                    for p in pf["positions"]:
                        marker = " ** NEW **" if p["symbol"] in new_syms else ""
                        log(
                            f"    {p['symbol']}: {p['direction']} @ {p['entry']:.4f} -> {p['current']:.4f}{marker}"
                        )
                    for sym in closed_syms:
                        log(f"    {sym}: ** CLOSED **")
            # Summary if all empty
            if all(len(pf["positions"]) == 0 for pf in cur_paper.values()):
                equities = ", ".join(
                    f"{k[:3].upper()}=${v['equity']:,.0f}" for k, v in cur_paper.items()
                )
                log(f"  PAPER: 0 positions across all portfolios ({equities})")
        else:
            log(f"  PAPER: ERROR reading state - {cur_paper['error']}")

        # Save for next comparison
        prev_ib = cur_ib
        prev_paper = cur_paper

        # Wait (skip on last iteration)
        if i < ITERATIONS - 1:
            next_check = datetime.now(tz=UTC).strftime("%H:%M UTC")
            log(f"\n  Next check in {INTERVAL_SEC // 60} min (sleeping until ~{next_check} + 30m)")
            time.sleep(INTERVAL_SEC)

    log("\n" + "=" * 60)
    log(f"MONITOR LOOP COMPLETE: {ITERATIONS} iterations done")
    log("=" * 60)


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        log("\nMONITOR LOOP INTERRUPTED by user")
        sys.exit(0)
