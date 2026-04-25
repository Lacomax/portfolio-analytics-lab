"""Backup script: hot backup + retention tests.

Tests drive perform_backup / prune_old_backups directly with explicit
tmp_path paths — never calling daily_backup() to avoid touching the
real data/ directory.
"""

from __future__ import annotations

import gzip
from pathlib import Path

from scripts.backup_trading_db import perform_backup, prune_old_backups
from src.persistence.trading_db import TradingDB

# ---------------------------------------------------------------------------
# helpers
# ---------------------------------------------------------------------------


def _seed_db(path: Path) -> None:
    """Create a minimal TradingDB with one INITIAL cash event for HYBRID."""
    db = TradingDB(path=path)
    db.cash_events.record(portfolio="HYBRID", delta_cash=10000.0, reason="INITIAL")
    db.close()


# ---------------------------------------------------------------------------
# tests
# ---------------------------------------------------------------------------


def test_backup_produces_readable_db(tmp_path: Path) -> None:
    """Uncompressed backup round-trip: source DB → backup → restore → assert."""
    source = tmp_path / "trading.db"
    _seed_db(source)

    dest = tmp_path / "backups" / "trading_db_test.db"
    perform_backup(source=source, dest=dest, compress=False)

    assert dest.exists(), "Backup file was not created"

    # Open backup and verify cash sum
    db2 = TradingDB(path=dest)
    sums = db2.cash_events.sum_by_portfolio()
    db2.close()

    assert sums.get("HYBRID") == 10000.0


def test_backup_gzipped(tmp_path: Path) -> None:
    """Compressed (.db.gz) backup: decompress, reload, assert same data."""
    source = tmp_path / "trading.db"
    _seed_db(source)

    dest = tmp_path / "backups" / "trading_db_test.db.gz"
    perform_backup(source=source, dest=dest, compress=True)

    assert dest.exists(), "Gzipped backup file was not created"
    assert dest.suffix == ".gz", "Expected .gz suffix"

    # Decompress to a new path and reload
    restored = tmp_path / "restored.db"
    with gzip.open(dest, "rb") as f_in, restored.open("wb") as f_out:
        f_out.write(f_in.read())

    db3 = TradingDB(path=restored)
    sums = db3.cash_events.sum_by_portfolio()
    db3.close()

    assert sums.get("HYBRID") == 10000.0


def test_retention_keeps_correct_count(tmp_path: Path) -> None:
    """prune_old_backups(keep_daily=7): 15 files in → 7 files out."""
    backups_dir = tmp_path / "backups"
    backups_dir.mkdir()

    # Seed 15 dummy backup files with distinct names so sorted() order is stable
    for i in range(15):
        (backups_dir / f"trading_db_202601{i:02d}_0000.db.gz").write_bytes(b"x")

    prune_old_backups(backups_dir, keep_daily=7)

    remaining = list(backups_dir.glob("trading_db_*.db*"))
    assert len(remaining) == 7, f"Expected 7 files, got {len(remaining)}"
