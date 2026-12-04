# verify_T1_tech_decisions_di — adversarial verification (data-integrity lens)

Verifier: verify/T1_tech decisions_di · Date: 2026-10-22 · READ-ONLY
Claim under test (T1_tech): decisions = 3,647,641 SKIP rows (99.97 %) in 29 days; subtype/details/signal_score/
threshold_value/actual_value NULL in 100 % of SKIPs; 65 % portfolio-state reasons (CB 24.5, daily loss 19.1,
cash 15.8, market closed 5.8) repeated per symbol on every scan; change-only logging on (portfolio, symbol,
reason-family) => x27.5 fewer rows; dead indexes idx_decisions_subtype + idx_signals_status; 1.96 GB DB grows
~2 GB/month (~24 GB/yr as-is, ~35 GB/yr full uptime) inside OneDrive with 4,070/12,169 files (635 MB, 3,047 .git
objects) dehydrated, 22 '-HP_OMEN' conflict copies, git cherry 'mmap failed'.

Work dir: C:/Users/user/AppData/Local/Temp/claude/C--Users-user-OneDrive-Dokumente-13-Claude-ai-Personal-Tradebot/20ca5cfc-99be-4486-b6ab-7a3076fe9f95/scratchpad/recon/work/verify/T1_tech/decisions_di/
(originals decisions_growth.py / decisions_uptime.py copied there unchanged before any work; a copy was also
placed in work/verify/T1_tech/ — identical bytes/mtime to the T1 originals.)

Status: IN PROGRESS

## Progress log (incremental)

### R1. Re-execution of the cited scripts (unchanged copies)
- Ran `"C:/Users/user/anaconda3/envs/tradebot/python.exe" -I decisions_growth.py` and `... decisions_uptime.py` from
  work/verify/T1_tech/decisions_di/ -> decisions_growth.rerun.out.txt / decisions_uptime.rerun.out.txt.
- `diff` against T1's .out.txt after dropping the timing lines: IDENTICAL for both. All T1 SQL numbers reproduce
  (3,647,641 SKIP of 3,648,661; 100 % NULL subtype/details/score/quality/threshold/actual among SKIP; families
  24.5/19.1/15.8/5.8 %; change-only 132,637 -> x27.5; exact-reason 314,874 -> x11.6; signals.status 100 % 'new').

### R2. Survivorship of the DB snapshot
- Repo `data/trading.db`: 1,956,978,688 B, mtime 2026-05-27 14:04:39, attr 0x80420 (pinned); NO `-wal`/`-shm` in the
  repo data dir. Snapshot = same size + same mtime. Header: WAL mode (bytes 18/19 = 2), page_size 4096,
  db_size_pages 477,778, freelist 0, change counter 470,527. => no un-checkpointed WAL content was left behind;
  the snapshot is the complete DB as it exists in the repo.

### R3. Code path (why the SKIP columns are NULL) — structural, not a data accident
- paper_trader_v4.py:2045/2047 `self._log_decision("SKIP", pname.upper(), symbol, reason)` passes no details;
  StateManager.log_decision (src/paper_trading/state_manager.py:1291-1325) only forwards subtype from details and
  never accepts signal_score/threshold/actual, so DecisionsRepo.log (src/persistence/trading_db/repositories/
  decisions.py:66-111) writes NULL for them. Same code at HEAD (39e8faf): a restart would keep producing NULLs.
- SKIP is logged per (signal in scan list) x (non-paused portfolio) whenever can_enter is False
  (paper_trader_v4.py:1877-2047). check_base_entry_criteria order (entry_pipeline.py:342-482): circuit breaker ->
  cooling -> daily loss -> emergency halt -> market closed / no live price / EOD -> cooldown -> correlation -> VIX ->
  cash. First failing check = logged reason, so portfolio-state reasons mask all symbol-level reasons.
- "Market closed" is a per-symbol exchange-hours state, not a portfolio state (labeling nuance).

### R4. Index usage (code grep over src/, cli/, scripts/, paper_trader_v4.py; archive/ excluded)
- idx_decisions_subtype: only reader is DecisionsRepo.count_by_subtype (`WHERE subtype IS NOT NULL AND ts >= ?`),
  which is called ONLY from tests/test_trading_db_decisions_repo.py. No production caller.
- idx_signals_status: production signals writer (trading_db/repositories/signals.py:160-180) always inserts
  status='new' and nothing updates it; the only status filters are in legacy src/persistence/signal_store.py
  (default DB data/signals.db; SignalStore() is instantiated only in tests/plans). per_symbol_stats uses
  `CASE WHEN s.status='traded'` (no WHERE, index not usable).

### R5. OneDrive (re-measured ~22:05 local with an independent method)
- Script work/verify/T1_tech/decisions_di/v_onedrive_scan.py (os.scandir + DirEntry.stat; attributes come from the
  directory entry, no file open, no hydration) -> v_onedrive_scan.out.txt.
- files=12,169 (= T1), dirs=591. RECALL_ON_DATA_ACCESS (0x400000): 4,067 files, 634,911,934 B (634.9 MB / 605.5 MiB).
  T1 said 4,070 / 635 MB: -3 files of drift in ~1 h (e.g. .git/FETCH_HEAD is now hydrated 0x20).
  .git/objects: 3,047 of 5,456 loose-object files dehydrated (= T1). The 2 pack .pack/.idx are local; their .rev are
  dehydrated. Python sees no REPARSE/OFFLINE bits (placeholder attributes are disguised for this process), so the
  0x400000 bit is the operative test; T1's PowerShell view (0x501620) included them.
- '-HP_OMEN' names: 22 files, 0 dirs (= T1): .git/FETCH_HEAD-HP_OMEN, .git/index-HP_OMEN, 8 ON.DE parquet in
  data/ohlcv_cache, 6 + 6 in the two backup dirs.
- OneDrive client IS running (OneDrive.exe x2 + OneDrive.Sync.Service since 2026-10-20 07:48).
- git: `git cherry origin/main origin/fix/decision-type-enter-to-entry` -> "fatal: mmap failed: Invalid argument"
  (exit 128), reproduced twice and on origin/fix/mcl-expiry-rule; also with `-c pack.readReverseIndex=false`.
  Mechanism isolated: `git cat-file -t` on 3 DEHYDRATED loose objects (00039674..., 0070f76d..., 00ac5037...) ->
  "fatal: mmap failed: Invalid argument"; on 3 LOCAL loose objects -> commit/blob/tree OK. => the mmap failure is
  caused by dehydrated loose objects (git maps them; the cloud recall does not happen for the mapping), even with
  the OneDrive client running. core.packedGitWindowSize=32m is set in the user-global ~/.gitconfig (git config --show-origin), not in the repo config.

### R6. New SQL checks (work/verify/T1_tech/decisions_di/v_decisions_di.py -> v_decisions_di.out.txt, cp1252 text)
- Types: SKIP 3,647,641 (99.9720 %), EXIT 599, ENTRY 404, PARTIAL_EXIT 17; total 3,648,661.
- Window: 2026-04-28T17:17:21Z -> 2026-05-27T12:04:37Z = 28.78 elapsed days, 29 distinct UTC dates with rows
  (2026-05-10 has none; 30 calendar dates). "29 days" = dates with data; elapsed time is 28.8 d.
- Timezone/format: every ts ends '+00:00' (3,648,657 with microseconds, 4 without); julianday parse failures 0.
  Day bucketing by substr(ts,1,10) is consistent UTC.
- id-vs-ts order: 15 backward steps in id order; 14 are SKIP rows 0.1-4.9 s (concurrent writers), 1 is an ENTRY
  (HYBRID MET-FUT) 4,827 s back. Irrelevant for per-(portfolio,symbol) SKIP sequences (spec B orders by ts).
- NULLs: SKIP rows: subtype, details, signal_score, signal_quality, threshold_value, actual_value are IS NULL in
  3,647,641/3,647,641 (no '' strings). Non-SKIP: subtype NULL in 1,020/1,020 too (so idx_decisions_subtype indexes
  only NULLs table-wide); details present in all 1,020; signal_score present in only 4.
- Duplicates: distinct (ts,portfolio,symbol,reason) = 3,647,641 = rows (no exact dups); zero cases of two SKIPs for
  the same (portfolio,symbol) within 60 s => at most one SKIP per (portfolio,symbol) per scan cycle (no double logging).
- Families: T1 shares reproduce to 2 dp (24.52 / 19.09 / 15.85 / 5.77 %; sum 65.23 %). 3,144 distinct families
  (case-folding changes nothing) because "High correlation with <SYM>", "MAX ...", "Futures sizing=0 ..." carry
  variable text before ':'/'('. This granular family definition is what the x27.5 uses.

### R7. Exact storage split (b-tree walk, work/verify/T1_tech/decisions_di/v_btree_pages.py -> v_btree_pages.out.txt)
- No dbstat in either local sqlite build (3.45.3 base, 3.51.1 tradebot), so pages were counted by walking every
  b-tree from sqlite_master root pages: 477,774 of 477,778 pages accounted.
- decisions table 94,179 pages (385.8 MB, 19.7 %) + idx_portfolio_ts 359.8 MB + idx_symbol_ts 339.2 MB +
  idx_type_ts 332.9 MB + idx_subtype 37.6 MB = 1,455.2 MB = 74.4 % of the file (399 B/row incl. indexes).
  signals 471.4 MB (24.1 %, 619 B/row; idx_signals_status 10.4 MB). snapshots 29.3 MB (1.5 %).
  => T1's notes say decisions is "roughly half the file": it is ~three quarters (not part of the tested claim).
  The two 'dead' indexes = 48.0 MB = 2.5 % of the file.

### R8. Growth re-estimate (v_growth.py -> v_growth.out.txt): rows/day x exact bytes/row, per-day uptime
- Model check: sum of per-day estimated bytes = 1.956 GB vs file 1.957 GB.
- As-is: 68.0 MB/day over the 28.78-day span -> 2.07 GB/month -> 24.8 GB/yr (T1 "~24").
- Full uptime: pooled 4.10 MB per up-hour (477.1 up-hours) -> 35.9 GB/yr; 15 days with >= 23 h up (14 weekdays,
  1 Sunday) -> weekday mean 99.9 MB, weekend 81.1 MB -> 34.5 GB/yr (2.9 GB/month). T1 "~35" confirmed.
- Fragility: MB per up-hour varies 3.4-5.4 across full days (early May 4.6-5.4, 05-18..21 3.4-3.7; decisions/day
  on full days fell from 200-247 K to 144-161 K), so a full-uptime band is ~30-47 GB/yr; linear and regime-dependent.

### R9. "Repeated per symbol on every scan" (v_decisions_di.out.txt section 8)
- Gap between consecutive SKIPs of the same (portfolio, symbol), 3,645,921 gaps: p10 2.46, p25 2.66, p50 3.72,
  p75 5.02, p90 9.35, p99 53.6 min; 2.98 % of gaps > 15 min. => one SKIP per pair per scan cycle (~2.5-5 min).
- Coverage within (portfolio, UTC hour) where the family occurs = distinct symbols with that family / distinct
  symbols with any SKIP:
  Circuit breaker 99.1 % (582 portfolio-hours, ~145 symbols/h, 13.8 rows per symbol-hour);
  Daily loss limit 99.8 % (402 h, ~156 symbols/h, 13.9);  Insufficient cash 28.1 % (1,541 h, ~34 symbols/h, 14.5);
  Market closed 14.9 % (1,520 h, ~16 symbols/h, 14.0).
  => CB + daily loss (43.6 % of SKIP rows) are portfolio-wide states stamped on ~every scanned symbol every cycle.
  Cash (15.8 %) is portfolio cash vs a per-symbol min cost (1 share/contract margin + commission) and is the LAST
  base check, so it hits ~28 % of symbols. Market closed (5.8 %) is exchange-hours state per symbol. Each family
  repeats every cycle for the symbols it applies to. Strictly portfolio-level = 59.5 %; 65.2 % only with market closed.
- CB texts are all "Circuit breaker: Portfolio heat: X% >= 6.0%" in the top 3 (portfolio heat breaker).
- Side correction to T1 notes (not in the tested claim): "High correlation with X" families total 514,158 rows =
  14.1 % of SKIPs, not "~6 % combined".

### R10. Change-only compression, alternative specs (section 9; kept rows; SKIP rows / kept)
  A T1 replica (family, order by id) 132,637 x27.5 | B order by ts x27.5 | C case-folded x27.5 |
  J digit-normalized reason 134,777 x27.1 | I exact text 314,874 x11.6 (= T1) |
  G + daily re-log 143,685 x25.4 | F + re-log after gap > 60 min 147,018 x24.8 | E gap > 30 min 153,365 x23.8 |
  D gap > 15 min 202,506 x18.0 | K digit-norm + gap > 15 min 203,732 x17.9 | H gap > 15 min + daily 205,768 x17.7.
- x27.5 is exact and robust for the stated rule, but it is the never-forget upper bound: a key that drops out of
  the scan list and returns with the same family is not re-logged, so the log would then imply a state that was
  never evaluated. A logger that re-logs after an absence > 15 min (about 3+ missed cycles, or a restart) gives
  x18; 30-60 min thresholds or a daily re-log give x24-25. Row reduction is >= 94 % under every spec.
- Rows are not bytes: decisions incl. indexes = 1,455.2 MB (399 B/row). Under A it would be ~53 MB, under D/H
  ~81-83 MB; signals + snapshots + rest stay ~502 MB. File would be ~555-585 MB instead of 1,957 MB = x3.4-3.5
  smaller, i.e. ~0.59-0.62 GB/month as-is instead of 2.07 (signals would then be ~80 % of the file).

### R11. Growth spans (section 10)
- 68.0 MB/day on the decisions span (28.78 d) or the union span (28.82 d) -> 2.07 GB/month, 24.8 GB/yr;
  over 30 calendar dates 1.99 GB/month, 23.8 GB/yr. Only trades are backfilled before 04-28 (entry_ts from
  2026-04-15, 0.5 MB): no material pre-window data inflates the rate.
- Uptime proxies: snapshot gaps <= 15 min = 69.0 % (T1); hours with >= 1 decision row = 512/691 = 74.1 %.
  Full-uptime scaling 24.8/0.741 = 33.5 to 24.8/0.69 = 36.0 GB/yr; per-day model 34.5-35.9 (R8).

## VERDICT: WEAKENED (every count reproduced exactly; two analytic sentences overstated)
- Why weakened, not confirmed: (a) x27.5 is the never-forget upper bound; implementable re-log rules give
  x18 (gap > 15 min) to x24-25 (30-60 min / daily). (b) "portfolio-state reasons repeated per symbol on every scan"
  fits CB + daily loss only (43.6 pts of 65.2, ~99 % symbol coverage); cash reaches ~28 % and market closed
  ~15 % of symbols per hour, and market closed is exchange-hours state. Data facts below are NOT weakened.
- Exact reproduction: SKIP count/share, 100 % NULL fields (code-structural), family shares, x27.5 for the stated
  rule, dead indexes (data + no production query), size/growth arithmetic, 12,169 files, 3,047 dehydrated .git
  objects, 22 '-HP_OMEN' files, git 'mmap failed' (and its mechanism).
- Corrections: (1) portfolio-wide-on-every-symbol = CB + daily loss = 43.6 %; with cash 59.5 %; 65.2 % only by
  counting exchange-hours "Market closed"; cash/market-closed hit 28 % / 15 % of symbols per hour.
  (2) x27.5 = upper bound; implementable re-log rules give x18-25; bytes shrink only x3.4-3.5 because signals is
  24 % of the file and untouched. (3) "29 days" = 29 UTC dates with rows; elapsed 28.78 d; 05-10 empty.
  (4) Dehydrated count drifts (4,067 now vs 4,070); 12 of the 22 conflict copies are backups of earlier conflict
  copies (~10 distinct conflict events). (5) Dead indexes are dead under the current write path only.
  (6) Full-uptime band ~30-47 GB/yr (regime-dependent; weekend rate from 1 full day).
- Strengthening: decisions is 74.4 % of the file (not "roughly half"); git mmap failure is caused by dehydrated
  loose objects (3,047 of 5,456 unreadable by git: `git cat-file -t` fails on them, works on local ones) even with
  the OneDrive client running.
- Guardrail: `git -C <repo> status --porcelain` -> empty output, exit 0 (run before the verdict and again as the last command).

Status: COMPLETE
