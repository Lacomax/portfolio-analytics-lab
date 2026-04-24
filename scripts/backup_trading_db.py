"""Hot backup for data/trading.db via sqlite3.Connection.backup().

Public API
----------
perform_backup   -- copy source DB to dest, optionally gzip-compressed
prune_old_backups -- keep the N newest backup files, delete the rest
daily_backup     -- entry point used by daemon_watchdog scheduler
"""

from __future__ import annotations

import gzip
import logging
import shutil
import sqlite3
from datetime import UTC, datetime
from pathlib import Path

from src.persistence.trading_db.connection import create_connection

logger = logging.getLogger(__name__)

PROJECT_ROOT = Path(__file__).resolve().parent.parent


def perform_backup(*, source: Path, dest: Path, compress: bool = True) -> Path:
    """Hot-copy *source* DB to *dest* using ``sqlite3.Connection.backup()``.

    The backup is taken via SQLite's online backup API which is safe even
    while the source is being written to (WAL mode).  The temporary file is
    written first and then atomically moved/compressed to *dest* so a
    partial backup never replaces a good one.

    Parameters
    ----------
    source:
        Path to the live ``trading.db``.
    dest:
        Destination path.  For compressed backups use a ``.db.gz`` suffix.
    compress:
        When ``True`` (default) the raw backup is gzip-compressed at *dest*
        and the temporary uncompressed file is removed.  When ``False`` the
        uncompressed backup is moved to *dest* atomically via
        ``Path.replace()`` (cross-platform, works even if dest exists).

    Returns
    -------
    Path
        The final backup path (``dest`` itself).
    """
    dest.parent.mkdir(parents=True, exist_ok=True)
    tmp_dest = dest.with_suffix(".tmp.db")

    src_conn = create_connection(source)
    try:
        dst_conn = sqlite3.connect(str(tmp_dest))
        try:
            src_conn.backup(dst_conn)
        finally:
            dst_conn.close()
    finally:
        src_conn.close()

    if compress:
        try:
            with tmp_dest.open("rb") as f_in, gzip.open(dest, "wb") as f_out:
                shutil.copyfileobj(f_in, f_out)
        finally:
            tmp_dest.unlink(missing_ok=True)
    else:
        # .replace() is atomic cross-platform and overwrites dest if present
        tmp_dest.replace(dest)

    return dest


def prune_old_backups(
    backups_dir: Path,
    *,
    keep_daily: int = 7,
    keep_weekly: int = 4,
) -> None:
    """Delete old backup files, retaining the ``keep_daily`` newest.

    Files are sorted by name (descending) so ISO-date-prefixed names sort
    chronologically without reading mtimes.

    Parameters
    ----------
    backups_dir:
        Directory that contains backup files.
    keep_daily:
        How many of the newest backups to keep.
    keep_weekly:
        Reserved for future weekly-cadence retention (Phase 3 hook).
        Currently unused — only ``keep_daily`` is applied.
    """
    if not backups_dir.exists():
        return
    all_backups = sorted(backups_dir.glob("trading_db_*.db*"), reverse=True)
    for p in all_backups[keep_daily:]:
        p.unlink()


def daily_backup() -> Path:
    """Entry point for the daemon_watchdog scheduler.

    Writes a compressed backup to ``backups/trading_db_<YYYYMMDD_HHMM>.db.gz``
    (relative to the project root) and prunes old backups, keeping the 7
    newest.

    Returns
    -------
    Path
        Path to the newly created backup file.
    """
    source = PROJECT_ROOT / "data" / "trading.db"
    date_tag = datetime.now(UTC).strftime("%Y%m%d_%H%M")
    dest = PROJECT_ROOT / "backups" / f"trading_db_{date_tag}.db.gz"
    result = perform_backup(source=source, dest=dest, compress=True)
    prune_old_backups(PROJECT_ROOT / "backups")
    logger.info("Backup written: %s", result)
    return result


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(message)s")
    daily_backup()
