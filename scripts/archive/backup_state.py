#!/usr/bin/env python3
"""
State Backup Automation Script
==============================
Backup trading bot state files with automatic rotation.

Usage:
    python scripts/backup_state.py              # Run backup
    python scripts/backup_state.py --dry-run    # Preview backup without writing
    python scripts/backup_state.py --list       # List existing backups
    python scripts/backup_state.py --restore YYYY-MM-DD  # Restore from backup
"""

import argparse
import gzip
import shutil
from datetime import datetime, timedelta
from pathlib import Path
from typing import Dict, List

# Configuration
BACKUP_DIR = Path(__file__).resolve().parent.parent / "backups"
DATA_DIR = Path(__file__).resolve().parent.parent / "data"
KEEP_DAYS = 7  # Keep backups for this many days

# Files to backup
STATE_FILES = [
    "paper_trading_v3.json",
    "paper_trading_ib_live.json",
    "paper_trading_ibkr.json",
    "v3_signals.json",
    "validated_watchlist.json",
]


def create_backup(dry_run: bool = False) -> Dict:
    """Create a backup of all state files."""
    today = datetime.now().strftime("%Y-%m-%d")
    backup_path = BACKUP_DIR / today

    result = {
        "date": today,
        "path": str(backup_path),
        "files_backed_up": [],
        "files_missing": [],
        "errors": [],
    }

    if dry_run:
        print(f"\n[DRY RUN] Would create backup at: {backup_path}")
    else:
        backup_path.mkdir(parents=True, exist_ok=True)
        print(f"\nCreating backup at: {backup_path}")

    for filename in STATE_FILES:
        src = DATA_DIR / filename
        if src.exists():
            if dry_run:
                size_kb = src.stat().st_size / 1024
                print(f"  Would backup: {filename} ({size_kb:.1f} KB)")
                result["files_backed_up"].append(filename)
            else:
                try:
                    dst = backup_path / filename
                    shutil.copy2(src, dst)
                    size_kb = src.stat().st_size / 1024
                    print(f"  Backed up: {filename} ({size_kb:.1f} KB)")
                    result["files_backed_up"].append(filename)
                except Exception as e:
                    result["errors"].append(f"{filename}: {e}")
                    print(f"  ERROR: {filename} - {e}")
        else:
            result["files_missing"].append(filename)
            if dry_run:
                print(f"  Skip (missing): {filename}")

    # Also backup decisions log (compressed)
    decisions_file = DATA_DIR / "v3_decisions.jsonl"
    if decisions_file.exists():
        if dry_run:
            size_kb = decisions_file.stat().st_size / 1024
            print(
                f"  Would backup: v3_decisions.jsonl ({size_kb:.1f} KB) -> compressed"
            )
        else:
            try:
                with open(decisions_file, "rb") as f_in:
                    with gzip.open(
                        backup_path / "v3_decisions.jsonl.gz", "wb"
                    ) as f_out:
                        shutil.copyfileobj(f_in, f_out)
                size_kb = decisions_file.stat().st_size / 1024
                print(
                    f"  Backed up: v3_decisions.jsonl ({size_kb:.1f} KB) -> compressed"
                )
                result["files_backed_up"].append("v3_decisions.jsonl.gz")
            except Exception as e:
                result["errors"].append(f"v3_decisions.jsonl: {e}")

    return result


def cleanup_old_backups(dry_run: bool = False) -> List[str]:
    """Remove backups older than KEEP_DAYS."""
    removed = []
    cutoff = datetime.now() - timedelta(days=KEEP_DAYS)

    if not BACKUP_DIR.exists():
        return removed

    for backup_dir in BACKUP_DIR.iterdir():
        if not backup_dir.is_dir():
            continue

        try:
            # Parse date from directory name
            dir_date = datetime.strptime(backup_dir.name, "%Y-%m-%d")
            if dir_date < cutoff:
                if dry_run:
                    print(f"  Would remove: {backup_dir.name}")
                else:
                    shutil.rmtree(backup_dir)
                    print(f"  Removed: {backup_dir.name}")
                removed.append(backup_dir.name)
        except ValueError:
            # Skip directories that don't match date format
            pass

    return removed


def list_backups() -> None:
    """List all existing backups."""
    print("\n" + "=" * 60)
    print("EXISTING BACKUPS")
    print("=" * 60)

    if not BACKUP_DIR.exists():
        print("No backups found.")
        return

    backups = sorted(BACKUP_DIR.iterdir(), reverse=True)
    if not backups:
        print("No backups found.")
        return

    print(f"\n{'Date':<12} {'Files':<8} {'Size':<12} {'Path'}")
    print("-" * 60)

    for backup_dir in backups:
        if not backup_dir.is_dir():
            continue

        files = list(backup_dir.glob("*"))
        total_size = sum(f.stat().st_size for f in files if f.is_file())
        size_str = (
            f"{total_size/1024:.1f} KB"
            if total_size < 1024 * 1024
            else f"{total_size/(1024*1024):.1f} MB"
        )

        print(f"{backup_dir.name:<12} {len(files):<8} {size_str:<12} {backup_dir}")


def restore_backup(date_str: str) -> bool:
    """Restore state files from a backup."""
    backup_path = BACKUP_DIR / date_str

    if not backup_path.exists():
        print(f"ERROR: Backup not found: {backup_path}")
        return False

    print(f"\nRestoring from: {backup_path}")
    print("WARNING: This will overwrite current state files!")

    # Confirm
    confirm = input("Type 'yes' to confirm: ")
    if confirm.lower() != "yes":
        print("Restore cancelled.")
        return False

    restored = []
    errors = []

    for backup_file in backup_path.glob("*"):
        if backup_file.suffix == ".gz":
            # Decompress
            dst = DATA_DIR / backup_file.stem
            try:
                with gzip.open(backup_file, "rb") as f_in:
                    with open(dst, "wb") as f_out:
                        shutil.copyfileobj(f_in, f_out)
                print(f"  Restored: {dst.name}")
                restored.append(dst.name)
            except Exception as e:
                errors.append(f"{backup_file.name}: {e}")
        else:
            # Copy directly
            dst = DATA_DIR / backup_file.name
            try:
                shutil.copy2(backup_file, dst)
                print(f"  Restored: {dst.name}")
                restored.append(dst.name)
            except Exception as e:
                errors.append(f"{backup_file.name}: {e}")

    print(f"\nRestored {len(restored)} files")
    if errors:
        print(f"Errors: {len(errors)}")
        for e in errors:
            print(f"  - {e}")

    return len(errors) == 0


def main():
    parser = argparse.ArgumentParser(description="State Backup Automation")
    parser.add_argument(
        "--dry-run", action="store_true", help="Preview without writing"
    )
    parser.add_argument("--list", action="store_true", help="List existing backups")
    parser.add_argument("--restore", type=str, help="Restore from date (YYYY-MM-DD)")
    parser.add_argument(
        "--no-cleanup", action="store_true", help="Skip cleanup of old backups"
    )
    args = parser.parse_args()

    print("=" * 60)
    print("STATE BACKUP AUTOMATION")
    print("=" * 60)
    print(f"Date: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")

    if args.list:
        list_backups()
        return

    if args.restore:
        success = restore_backup(args.restore)
        return 0 if success else 1

    # Create backup
    result = create_backup(dry_run=args.dry_run)

    # Cleanup old backups
    if not args.no_cleanup and not args.dry_run:
        print(f"\nCleaning up backups older than {KEEP_DAYS} days...")
        removed = cleanup_old_backups(dry_run=args.dry_run)
        if removed:
            print(f"Removed {len(removed)} old backup(s)")
        else:
            print("No old backups to remove")

    # Summary
    print("\n" + "=" * 60)
    print("BACKUP SUMMARY")
    print("=" * 60)
    print(f"  Files backed up: {len(result['files_backed_up'])}")
    print(f"  Files missing:   {len(result['files_missing'])}")
    print(f"  Errors:          {len(result['errors'])}")

    if result["errors"]:
        print("\nErrors:")
        for error in result["errors"]:
            print(f"  - {error}")


if __name__ == "__main__":
    main()
