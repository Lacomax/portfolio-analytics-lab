"""Backfill DB decisions table with ENTRY rows from v4_decisions.jsonl.

Pre-v3.137.2 the entry pipeline emitted ``type='ENTER'`` to
``state_manager.log_decision`` but the DB enum at
``src/persistence/trading_db/repositories/decisions.py::VALID_TYPES`` only
accepts ``{'SCAN', 'SKIP', 'ENTRY', 'EXIT', 'REJECTED'}``.  Each entry
silently fell through to the JSONL shadow with a ``WARNING`` line; the
DB ``decisions`` table missed every entry decision since the v3.135.0
cutover (2026-04-27).

This script replays JSONL ENTER rows as ENTRY rows in the DB.  Original
timestamps are preserved via raw ``INSERT`` so the audit trail keeps
its real ordering.  Idempotent: existing matches on
``(ts, portfolio, symbol, type='ENTRY')`` are skipped.

Recoverability is bounded by JSONL rotation -- rows already evicted from
``data/v4_decisions.jsonl`` cannot be recovered.  The active log holds
the last few entries; older rotations live in ``.bak`` files but those
typically pre-date the cutover or were rotated before the bug existed.

Usage
-----
    python scripts/backfill_decisions.py            # dry-run (default)
    python scripts/backfill_decisions.py --apply    # actually write
    python scripts/backfill_decisions.py --jsonl path/to/v4_decisions.jsonl
"""

from __future__ import annotations

import argparse
import json
import sqlite3
import sys
from pathlib import Path
from typing import Any

from src.persistence.trading_db.repositories.decisions import VALID_TYPES

PROJECT_ROOT = Path(__file__).resolve().parent.parent
DEFAULT_JSONL = PROJECT_ROOT / "data" / "v4_decisions.jsonl"
DEFAULT_DB = PROJECT_ROOT / "data" / "trading.db"

# Fields shipped at top level of each JSONL row.  Anything outside this
# set is bundled into ``details`` (matches the pattern that
# state_manager.log_decision uses on the live path).
TOP_LEVEL_FIELDS = frozenset({"timestamp", "type", "portfolio", "symbol", "reason"})


def _parse_enter_rows(jsonl_path: Path) -> list[tuple[int, dict[str, Any]]]:
    """Read jsonl_path and return ``(line_no, parsed_row)`` for each ENTER row."""
    rows: list[tuple[int, dict[str, Any]]] = []
    with jsonl_path.open(encoding="utf-8") as fh:
        for line_no, raw in enumerate(fh, start=1):
            line = raw.strip()
            if not line:
                continue
            try:
                obj = json.loads(line)
            except json.JSONDecodeError:
                # corrupt line -- skip silently; backfill is best-effort
                continue
            if obj.get("type") == "ENTER":
                rows.append((line_no, obj))
    return rows


def _is_already_in_db(
    conn: sqlite3.Connection,
    *,
    ts: str,
    portfolio: str | None,
    symbol: str | None,
) -> bool:
    cur = conn.execute(
        "SELECT 1 FROM decisions WHERE type='ENTRY' AND ts=? "
        "AND portfolio IS ? AND symbol IS ? LIMIT 1",
        (ts, portfolio, symbol),
    )
    return cur.fetchone() is not None


def _row_details(obj: dict[str, Any]) -> str | None:
    """Build the DB ``details`` JSON blob from non-top-level JSONL keys."""
    extras = {k: v for k, v in obj.items() if k not in TOP_LEVEL_FIELDS}
    return json.dumps(extras) if extras else None


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n", maxsplit=1)[0])
    parser.add_argument(
        "--apply",
        action="store_true",
        help="Actually write to DB (default: dry-run, prints plan only)",
    )
    parser.add_argument(
        "--jsonl",
        type=Path,
        default=DEFAULT_JSONL,
        help=f"Path to JSONL log (default: {DEFAULT_JSONL.relative_to(PROJECT_ROOT)})",
    )
    parser.add_argument(
        "--db",
        type=Path,
        default=DEFAULT_DB,
        help=f"Path to trading DB (default: {DEFAULT_DB.relative_to(PROJECT_ROOT)})",
    )
    args = parser.parse_args()

    if not args.jsonl.exists():
        print(f"ERROR: JSONL not found: {args.jsonl}", file=sys.stderr)
        return 1
    if not args.db.exists():
        print(f"ERROR: DB not found: {args.db}", file=sys.stderr)
        return 1

    if "ENTRY" not in VALID_TYPES:
        print(
            "ERROR: VALID_TYPES regression -- 'ENTRY' is no longer in the enum. "
            "Aborting before write.",
            file=sys.stderr,
        )
        return 2

    rows = _parse_enter_rows(args.jsonl)
    print(f"Found {len(rows)} JSONL row(s) with type='ENTER' in {args.jsonl.name}")
    if not rows:
        print("Nothing to backfill.")
        return 0

    conn = sqlite3.connect(str(args.db))
    try:
        plan: list[tuple[int, dict[str, Any]]] = []
        skipped = 0
        for line_no, obj in rows:
            ts = obj.get("timestamp")
            if not isinstance(ts, str):
                skipped += 1
                continue
            portfolio = obj.get("portfolio")
            symbol = obj.get("symbol")
            if _is_already_in_db(conn, ts=ts, portfolio=portfolio, symbol=symbol):
                skipped += 1
                continue
            plan.append((line_no, obj))

        print(f"  - {skipped} already in DB or malformed (skipped)")
        print(f"  - {len(plan)} would be inserted as type='ENTRY'")
        for line_no, obj in plan:
            ts = obj.get("timestamp", "?")
            portfolio = obj.get("portfolio", "?")
            symbol = obj.get("symbol", "?")
            reason = obj.get("reason", "")
            print(f"    [line {line_no}] {ts}  {str(portfolio):12s}  {symbol:12s}  {reason}")

        if not plan:
            return 0

        if not args.apply:
            print("\nDry-run mode. Re-run with --apply to write to DB.")
            return 0

        inserted = 0
        for _line_no, obj in plan:
            ts = obj["timestamp"]
            portfolio = obj.get("portfolio")
            symbol = obj.get("symbol")
            reason = obj.get("reason")
            details_json = _row_details(obj)
            conn.execute(
                "INSERT INTO decisions "
                "(ts, portfolio, symbol, type, subtype, reason, details, "
                " signal_score, signal_quality, threshold_value, actual_value) "
                "VALUES (?, ?, ?, 'ENTRY', NULL, ?, ?, ?, ?, NULL, NULL)",
                (
                    ts,
                    portfolio,
                    symbol,
                    reason,
                    details_json,
                    obj.get("score"),
                    obj.get("quality"),
                ),
            )
            inserted += 1
        conn.commit()
        print(f"\nInserted {inserted} ENTRY row(s).")
        return 0
    finally:
        conn.close()


if __name__ == "__main__":
    sys.exit(main())
