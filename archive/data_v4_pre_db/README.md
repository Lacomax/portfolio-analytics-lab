# V4 pre-DB JSON archive

After V4-DB cutover, this directory holds legacy JSON state files (`paper_trading_v4.json`, `ib_live_v4.json`, `v4_signals.json`, etc.) as immutable rollback snapshots. Do not modify.

Use `scripts/cutover_v4db.py --verify` to audit parity between JSON and SQLite, or restore from `backups/` for forward recovery.

Populated by `scripts/cutover_v4db.py --apply` at cutover time.
