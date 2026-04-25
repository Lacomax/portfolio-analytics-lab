# V4-DB Phase 2 Cutover Playbook

Operator procedure for the Sunday-evening cutover window (markets closed).

## Precondition checklist

- [ ] PR merged to `main` (SHA recorded: `_____________`)
- [ ] Python environment synced: `pip install -e .`
- [ ] All daemons stopped: `python daemon_watchdog.py --kill-zombies`
- [ ] `data/state/ipc_queue/*.json` — all empty (use `type` on Windows or `cat` on Unix)
- [ ] `pytest -m "" -n auto` — all green (one known pre-existing failure in `test_var_nondecreasing_in_confidence`, unrelated to V4-DB)
- [ ] Pre-cutover backup of `data/`:

  ```bash
  # Unix
  cp -r data/ data_pre_v4db_backup_$(date +%Y%m%dT%H%M%S)/
  # PowerShell
  Copy-Item -Recurse data "data_pre_v4db_backup_$(Get-Date -Format yyyyMMddTHHmmss)"
  ```

## Cutover steps (T-0 = 18:00 local Sunday)

### 1. Archive historical files

```bash
mkdir -p archive/data_v4_pre_db/backups archive/data_v4_pre_db/daily
mv data/v4_decisions.jsonl archive/data_v4_pre_db/ 2>/dev/null || true
mv data/paper_trading_v4.*.backup archive/data_v4_pre_db/backups/ 2>/dev/null || true
mv data/paper_trading_v4.*.daily archive/data_v4_pre_db/daily/ 2>/dev/null || true
mv data/signals.db archive/data_v4_pre_db/ 2>/dev/null || true
mv data/paper_trading_v4.json.bak archive/data_v4_pre_db/ 2>/dev/null || true
```

Windows PowerShell equivalent:
```powershell
New-Item -ItemType Directory -Force archive/data_v4_pre_db/backups, archive/data_v4_pre_db/daily | Out-Null
Move-Item data/v4_decisions.jsonl archive/data_v4_pre_db/ -ErrorAction SilentlyContinue
Move-Item data/paper_trading_v4.*.backup archive/data_v4_pre_db/backups/ -ErrorAction SilentlyContinue
# ...etc
```

### 2. Dry-run validation

```bash
python scripts/cutover_v4db.py --source data/paper_trading_v4.json --dry-run
```

Expected: `Dry-run OK. N portfolios would reconcile. Drifts: {...}`

**If drift > 0.01 on any portfolio:** STOP. Inspect legacy JSON. Either correct the JSON manually or abandon cutover.

### 3. Apply

```bash
python scripts/cutover_v4db.py --source data/paper_trading_v4.json --apply
```

### 4. Migrate breakers

```bash
python scripts/cutover_v4db.py --migrate-breakers
```

### 5. Verify

```bash
python scripts/cutover_v4db.py --verify
```

Expected: `All N portfolios reconciled. Drift: 0.00 across cash + positions + trade-linkage.`

### 6. Activate daemons

```bash
python daemon_watchdog.py --restart-all
```

### 7. Smoke-test (T+5 min)

- [ ] `python cli/status.py --full` — outputs expected portfolio table
- [ ] Telegram `/status`, `/positions`, `/trades`, `/metrics`, `/signals` — match expected per-portfolio data
- [ ] Telegram `/close AAPL HYBRID` (harmless no-op if no AAPL position) — queues request without error
- [ ] Dashboard loads at `http://localhost:8050` and renders all 5 portfolios + IB
- [ ] `tail -f logs/paper_trader_v4.log | grep -E "RECONCILE|CRITICAL|ERROR"` — no errors in first 5 min

## Rollback

**Trigger criteria** (any ONE):
- `ReconciliationError` in first or any subsequent scan cycle
- `paper_trader_v4` crash on first DB write
- Dashboard API 500 errors
- Telegram commands consistently error out (single transient fails are OK — check logs)
- `CRITICAL` log entries mentioning `trading.db` or `TradingDBError`

**Steps:**

```bash
python daemon_watchdog.py --kill-zombies
mv data/trading.db data/trading.db.failed_cutover_$(date +%s)
rm -rf data/state/breakers/  # StateStore state that got migrated to DB — roll back
# (Optionally preserve) rm -rf data/state/  # if fully reverting to pre-Phase-2 state layout
rm -rf data/
mv data_pre_v4db_backup_<TIMESTAMP>/ data/
git revert <MERGE-SHA> && git push origin main
python daemon_watchdog.py --restart-all
```

**RTO (recovery time objective):** ~5 min.
**RPO (recovery point objective):** 0 (complete pre-cutover backup taken above).

## Post-cutover (T+24h)

- [ ] Check for `ReconciliationError` / `TradingDBError` / `AppendOnlyViolation` in logs:
  ```bash
  grep -E "ReconciliationError|TradingDBError|AppendOnlyViolation" logs/paper_trader_v4.log
  ```
- [ ] Verify `/metrics` returns trade counters
- [ ] First daily backup at ≥02:00 local next day — verify `backups/` populated with a `trading_db_YYYYMMDD_HHMM.db.gz` file
- [ ] If all good: append a post-cutover note in `docs/CHANGELOG.md` updating v3.135.0 entry with exact cutover date and any notes

## Known concerns deferred to Phase 3

- `/signals` header shows `num_signals=0` for DB-sourced signals because Task 11's `_SignalAdapter` doesn't persist enrichment fields (`portfolio_flags`, `regime_ok`, etc.) as `components`. Individual signal rows render correctly; only the flags-summary header degrades. See follow-up task in TODO.
- Legacy `StateStore` still shadow-written from `state_manager`. Removal is a Phase 3 task.
- `signal_store.py` legacy module retained; archival is Phase 3.

## References

- **Design**: `docs/superpowers/specs/2026-04-23-v4-db-phase2-design.md`
- **Plan**: `docs/superpowers/plans/2026-04-23-v4-db-phase2.md`
- **Scripts**: `scripts/cutover_v4db.py`, `scripts/backup_trading_db.py`
- **CHANGELOG**: `docs/CHANGELOG.md` v3.135.0
