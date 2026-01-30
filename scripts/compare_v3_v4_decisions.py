#!/usr/bin/env python3
"""
Compare V3 and V4 decision logs to verify parity.

Usage:
    python scripts/compare_v3_v4_decisions.py                    # Compare recent decisions
    python scripts/compare_v3_v4_decisions.py --hours 24         # Last 24 hours
    python scripts/compare_v3_v4_decisions.py --detailed         # Show all differences
    python scripts/compare_v3_v4_decisions.py --realtime         # Watch mode (live comparison)

Expected: V3 and V4 should produce identical ENTER/EXIT decisions for the same signals.
Differences indicate bugs in the v4 migration.
"""

import argparse
import json
import time
from collections import defaultdict
from datetime import datetime, timedelta
from pathlib import Path
from typing import Dict, List, Optional, Tuple

# Paths
V3_DECISIONS = Path("data/v3_decisions.jsonl")
V4_DECISIONS = Path("data/v4_decisions.jsonl")


def load_decisions(filepath: Path, since: Optional[datetime] = None) -> List[Dict]:
    """Load decisions from JSONL file, optionally filtered by time."""
    if not filepath.exists():
        return []

    decisions = []
    with open(filepath) as f:
        for line in f:
            line = line.strip()
            if not line:
                continue
            try:
                d = json.loads(line)
                if since:
                    ts = datetime.fromisoformat(d.get("timestamp", "2000-01-01"))
                    if ts < since:
                        continue
                decisions.append(d)
            except (json.JSONDecodeError, ValueError):
                continue
    return decisions


def group_by_key(decisions: List[Dict]) -> Dict[str, List[Dict]]:
    """Group decisions by (timestamp_minute, symbol, portfolio, type)."""
    grouped = defaultdict(list)
    for d in decisions:
        # Group by minute to allow for small timing differences
        ts = d.get("timestamp", "")[:16]  # YYYY-MM-DDTHH:MM
        symbol = d.get("symbol", "UNKNOWN")
        portfolio = d.get("portfolio", "UNKNOWN")
        dtype = d.get("type", "UNKNOWN")
        key = f"{ts}|{symbol}|{portfolio}|{dtype}"
        grouped[key].append(d)
    return grouped


def compare_decisions(
    v3_decisions: List[Dict], v4_decisions: List[Dict], detailed: bool = False
) -> Tuple[int, int, List[Dict]]:
    """Compare V3 and V4 decisions and return (matches, mismatches, differences)."""
    v3_grouped = group_by_key(v3_decisions)
    v4_grouped = group_by_key(v4_decisions)

    all_keys = set(v3_grouped.keys()) | set(v4_grouped.keys())

    matches = 0
    mismatches = 0
    differences = []

    for key in sorted(all_keys):
        v3_list = v3_grouped.get(key, [])
        v4_list = v4_grouped.get(key, [])

        if len(v3_list) == len(v4_list) == 1:
            # Both have exactly one decision - compare
            v3_d = v3_list[0]
            v4_d = v4_list[0]

            # Compare key fields (ignore metadata differences)
            key_fields = ["type", "symbol", "portfolio", "direction"]
            if v3_d.get("type") == "ENTER":
                key_fields.extend(["shares", "entry_price", "stop_loss", "target"])
            elif v3_d.get("type") == "EXIT":
                key_fields.extend(["exit_reason", "exit_price", "pnl"])

            is_match = True
            field_diffs = {}
            for field in key_fields:
                v3_val = v3_d.get(field)
                v4_val = v4_d.get(field)
                # Allow small float differences
                if isinstance(v3_val, (int, float)) and isinstance(
                    v4_val, (int, float)
                ):
                    if abs(v3_val - v4_val) > 0.01:
                        is_match = False
                        field_diffs[field] = (v3_val, v4_val)
                elif v3_val != v4_val:
                    is_match = False
                    field_diffs[field] = (v3_val, v4_val)

            if is_match:
                matches += 1
            else:
                mismatches += 1
                differences.append(
                    {
                        "key": key,
                        "v3": v3_d,
                        "v4": v4_d,
                        "field_diffs": field_diffs,
                    }
                )

        elif len(v3_list) > 0 and len(v4_list) == 0:
            # V3 has decision, V4 doesn't
            mismatches += 1
            differences.append(
                {
                    "key": key,
                    "v3": v3_list[0],
                    "v4": None,
                    "issue": "V3 ONLY - V4 missing decision",
                }
            )

        elif len(v4_list) > 0 and len(v3_list) == 0:
            # V4 has decision, V3 doesn't
            mismatches += 1
            differences.append(
                {
                    "key": key,
                    "v3": None,
                    "v4": v4_list[0],
                    "issue": "V4 ONLY - V3 missing decision",
                }
            )

        else:
            # Multiple decisions in same minute - complex case
            mismatches += 1
            differences.append(
                {
                    "key": key,
                    "v3": v3_list,
                    "v4": v4_list,
                    "issue": f"MULTIPLE: v3={len(v3_list)}, v4={len(v4_list)}",
                }
            )

    return matches, mismatches, differences


def print_summary(
    v3_count: int,
    v4_count: int,
    matches: int,
    mismatches: int,
    differences: List[Dict],
    detailed: bool = False,
):
    """Print comparison summary."""
    print("\n" + "=" * 70)
    print("  V3 vs V4 Decision Comparison")
    print("=" * 70)

    print(f"\n  V3 decisions: {v3_count}")
    print(f"  V4 decisions: {v4_count}")
    print(f"  Matches:      {matches}")
    print(f"  Mismatches:   {mismatches}")

    if matches + mismatches > 0:
        parity = matches / (matches + mismatches) * 100
        print(f"  Parity:       {parity:.1f}%")

    if mismatches > 0:
        print(f"\n  [WARN]  {mismatches} DIFFERENCES FOUND")

        if detailed:
            print("\n" + "-" * 70)
            print("  Detailed Differences:")
            print("-" * 70)

            for i, diff in enumerate(differences[:20], 1):  # Limit to 20
                print(f"\n  [{i}] {diff['key']}")
                if "issue" in diff:
                    print(f"      Issue: {diff['issue']}")
                if "field_diffs" in diff:
                    for field, (v3_val, v4_val) in diff["field_diffs"].items():
                        print(f"      {field}: v3={v3_val} vs v4={v4_val}")

            if len(differences) > 20:
                print(f"\n      ... and {len(differences) - 20} more differences")
        else:
            print("      (use --detailed to see differences)")
    else:
        print("\n  [OK] PERFECT PARITY - V3 and V4 decisions match!")

    print("\n" + "=" * 70 + "\n")


def realtime_watch(hours: float = 1):
    """Watch decisions in realtime and alert on differences."""
    print("\n🔄 Realtime comparison mode (Ctrl+C to exit)")
    print("=" * 50)

    last_v3_count = 0
    last_v4_count = 0
    since = datetime.now() - timedelta(hours=hours)

    try:
        while True:
            v3_decisions = load_decisions(V3_DECISIONS, since)
            v4_decisions = load_decisions(V4_DECISIONS, since)

            # Check for new decisions
            if len(v3_decisions) != last_v3_count or len(v4_decisions) != last_v4_count:
                matches, mismatches, diffs = compare_decisions(
                    v3_decisions, v4_decisions
                )

                now = datetime.now().strftime("%H:%M:%S")
                status = "[OK]" if mismatches == 0 else "[WARN]"
                print(
                    f"[{now}] {status} V3={len(v3_decisions)} V4={len(v4_decisions)} "
                    f"Match={matches} Diff={mismatches}"
                )

                if diffs:
                    for diff in diffs[-3:]:  # Show last 3 new differences
                        print(
                            f"         ↳ {diff.get('issue', diff.get('key', 'Unknown'))}"
                        )

                last_v3_count = len(v3_decisions)
                last_v4_count = len(v4_decisions)

            time.sleep(30)  # Check every 30 seconds

    except KeyboardInterrupt:
        print("\n\nStopped.")


def main():
    parser = argparse.ArgumentParser(description="Compare V3 and V4 trading decisions")
    parser.add_argument(
        "--hours", type=float, default=24, help="Hours to look back (default: 24)"
    )
    parser.add_argument(
        "--detailed", action="store_true", help="Show detailed differences"
    )
    parser.add_argument(
        "--realtime", action="store_true", help="Watch mode for live comparison"
    )
    args = parser.parse_args()

    if args.realtime:
        realtime_watch(args.hours)
        return

    since = datetime.now() - timedelta(hours=args.hours)

    print(f"\nLoading decisions from last {args.hours} hours...")
    v3_decisions = load_decisions(V3_DECISIONS, since)
    v4_decisions = load_decisions(V4_DECISIONS, since)

    if not v3_decisions and not v4_decisions:
        print("\n[WARN]  No decisions found in either log!")
        print("   Make sure both V3 and V4 are running.")
        print(f"   V3 log: {V3_DECISIONS} (exists: {V3_DECISIONS.exists()})")
        print(f"   V4 log: {V4_DECISIONS} (exists: {V4_DECISIONS.exists()})")
        return

    matches, mismatches, differences = compare_decisions(
        v3_decisions, v4_decisions, args.detailed
    )
    print_summary(
        len(v3_decisions),
        len(v4_decisions),
        matches,
        mismatches,
        differences,
        args.detailed,
    )


if __name__ == "__main__":
    main()
