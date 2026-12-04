# verify T1_tech section 3 (test suite leaks into production state/logs) — EMPIRICAL lens

Agent: verify/T1_tech/testleak_empirical · 2026-10-22 · READ-ONLY on the repo
Scripts + outputs: C:/Users/user/AppData/Local/Temp/claude/C--Users-user-OneDrive-Dokumente-13-Claude-ai-Personal-Tradebot/20ca5cfc-99be-4486-b6ab-7a3076fe9f95/scratchpad/recon/work/verify/T1_tech/testleak_empirical/

Status: IN PROGRESS

## E0. Cited repro re-run (find)
Command (bash, cwd = repo): `find data logs -newermt '2026-10-22' -type f -printf ...` -> find_newer_20261022.out.txt
- 8 files, mtimes 2026-10-22 19:40:24 -> 19:41:51 local: data/state/cache/sector.json, signals/v4.json, ipc_queue/{pending,close_paper,close_ib}.json,
  logs/telegram_daemon.log, data/state/portfolio/v4.json, logs/paper_trader_v4.log. No trading.db* in the list.
- `git status --porcelain` at start: empty (exit 0).

## E1. JSON summaries (e1_ipc_summary.py, python -I, read-only open())
- pending.json: pending=306 (EXIT 189, PARTIAL_EXIT 117; AAPL 225, MSFT 27, BTC-USD 18, TSLA/MES-FUT/MNQ-FUT/IBUS500-CFD 9 each;
  timestamps 2026-07-03 x272, 2026-10-22 x34); sent=100.
  First item = {"type":"EXIT","portfolio":"SMART","symbol":"AAPL","pnl":100.0,"reason":"TARGET","entry_price":150.0,"exit_price":160.0,...}.
- close_ib.json: 7 items, AAPL 5 / NVDA 2; reasons MANUAL_TELEGRAM_ALL 4, MANUAL_TELEGRAM 2, DEFERRED_STOP_LOSS 1.
- close_paper.json: 6 items, all AAPL (conservative 4, carver 2).
- portfolio/v4.json: only HYBRID, equity 10,100, cash 10,100, 0 positions, scan_count 0 (fixture shape).
- signals/v4.json: one TSLA fixture signal (250/240/270, _cache_time 1745500000 = 2025-04-24).
=> All counts in the claim reproduce exactly.

## E2. Run clustering (e2_run_clusters.py; gap > 120 s splits runs)
- pending: 7 time clusters: 07-03 12:18 (68), 12:22 (34), 12:25 (34), 12:27 (34), 12:29 (34), 12:37 (68), 10-22 17:40 (34).
  Every cluster is an integer multiple of ONE identical 34-item signature => 272/34 = 8 suite passes on 07-03 + 1 on 10-22.
  Deterministic per-run signature = strong evidence of test origin (not a live bot; bot down since 2026-05-27).
- `sent` list (100) = REAL May notifications only (2026-05-22 x75, 05-26 x22, 05-27 x3; e.g. HYBRID SAP.DE FRIDAY_CLOSE).
  => no test ever drained production `pending`; leaks only accumulate (+34 per local full run).
- close_ib: 07-03 12:18:50 (1: AAPL DEFERRED_STOP_LOSS, retry_count 0), 07-03 12:39:56 (3 MANUAL*), 10-22 17:40:35 (3 MANUAL*).
  => the 10-22 run wrote only MANUAL_* items (1 h TTL). The only DEFERRED_* (24 h TTL) item came from ONE of the 07-03 runs.
- close_paper: 07-03 12:39:56 (3), 10-22 17:40:34-35 (3).
- unsent.json: empty, mtime 2026-05-27.

## Safety setup
- tripwire.py snap: production data/** + logs/** (stat for all 1,438 entries; sha256 for data/state/** and logs/*.log;
  3 rotated logs unreadable -> ERR) BEFORE any execution -> tripwire_before.json. Diff after all runs: see end.
- guard.py: sys.addaudithook in every driver process: blocks+records writes/renames/removes/sqlite-connects under the
  production root, blocks imports of src.telegram*/src.ib_live*/paper_trader_v4/telegram_daemon/daemon_watchdog/telegram/ib_async,
  blocks non-loopback network + IB ports, blocks subprocesses; sys.dont_write_bytecode; TELEGRAM_* blanked; python -I -B.
- Code runs from a scratch copy repo_copy/ (src/ + 10 test files + config.yaml + pyproject.toml + 2 registry JSONs; no .env);
  driver asserts src.__file__ is under the copy (editable finder maps `src` to production otherwise).

## D1. "All 306 will be sent on next daemon start" (d1_pending_format.py; python -I -B)
Real `src.utils.notification_queue` (copy) against a scratch COPY of production pending.json + a synthetic probe dated 2020-01-01:
- get_pending_notifications() returned 307/307 items incl. the 2020 probe (ages 2.4 h .. 59,684 h) => NO age filter on the pending path.
  (The 1 h TTL exists only for the separate `unsent` retry queue: _UNSENT_MAX_AGE_SECONDS=3600, get_unsent_notifications.)
- format_notification_message: 307 ok, 0 exceptions, 0 empty (95-134 chars) => no item would abort the loop or be skipped.
  Sample: "EXIT LONG | SMART / [US] AAPL / P&L: $+100.00 (+6.7%) / Hold: 1h 0m / Target (14:18)" — time only, no date, so a
  phantom reads like a real exit today. IB items render as "EXIT LONG | IB / [US] AAPL / P&L: $+50.00 ...".
- After the drain: pending=0, sent=100 (all moved atomically before sending). 2nd call returns 0.
- Read-only code checks: scheduler.check_notifications (src/telegram/scheduler.py:88-102) sends every item via
  _send_with_retry; first run 10 s after start (telegram_daemon.py:131 notification_first_check_seconds default 10;
  interval 30 s); RetryAfter honoured up to 3 attempts, failures go to `unsent` (1 h TTL). No purge of ipc_queue/pending
  anywhere in non-test code: grep over src/ cli/ scripts/ paper_trader_v4.py telegram_daemon.py daemon_watchdog.py finds
  only the notification_queue functions; daemon_watchdog --reset-portfolios deletes paper_trading_v4.json, v4_decisions.jsonl,
  resets circuit_breaker_state.json, removes STOP_TRADING — not the IPC queue. drop_pending_updates=True (l.1123) is
  Telegram's inbound update queue.
- Guard: 0 production-write violations, 0 blocked imports/network/processes.
=> CONFIRMED: on the next Telegram-daemon start all 306 phantom messages are dequeued within ~10 s and pushed to the owner's chat
   (pace limited only by Telegram flood control; any send that exhausts RetryAfter goes to `unsent` and is retried for 1 h).

## E3. Close-queue TTL replay (e3_ttl_replay.py; logic replicated from paper_trader_v4.py:1514-1531 and exit_pipeline.py:1358-1377)
- IB: age from `requested_at`; ttl = 86400 if "DEFERRED_" IN reason (substring) else 3600. Paper: ttl 3600 for all.
- Both are FAIL-OPEN: missing, unparseable or naive (tz-less) `requested_at` => request is processed (probes: kept=True).
  Test-written items carry tz-aware timestamps, so they ARE subject to the TTL.
- Right now (2026-10-22 20:07 UTC): IB kept 0/7, paper kept 0/6 => nothing is live today.
- 30 min after the 10-22 run: IB 3/7 live (AAPL 10, AAPL 10, NVDA 3; MANUAL_*), paper 3/6 live. 2 h after: 0.
- Why no DEFERRED_* item from the 10-22 run: close_queue._append (src/utils/close_queue.py:101-129) dedups by symbol; an
  AAPL item has sat in the queue since 07-03 12:18:50, so later DEFERRED_STOP_LOSS AAPL appends were skipped. In a clean
  queue each run DOES write one (D2 reproduced it). MANUAL_* items bypass dedup (written via transact_*_close_requests in
  src/telegram/commands_actions.py:48-55; telegram tests not run per guardrail -> attributed statically).

## D2. Causal repro (d2_pytest_leak.py; python -I -B; in-process pytest, -o addopts= -p no:xdist -p no:cacheprovider -m "not slow")
Copy at <scratchpad>/rc (first attempt at a deeper path failed: Windows MAX_PATH made src/persistence/trading_db a namespace
package -> conftest ImportError; moved copy, no code changed). data/state and logs of the copy start EMPTY. basetemp <scratchpad>/bt.
Command: python -I -B d2_pytest_leak.py <work> <scratchpad>/rc <scratchpad>/bt tests/test_exit_pipeline.py tests/test_exit_pipeline_ib.py
  tests/test_overnight_holding.py tests/test_partial_exit_winrate.py tests/test_close_queue_normalization.py tests/test_paper_executor.py
  tests/test_legacy_adapters.py tests/test_save_state_partial_exit.py   (13.7 s)
- Writes went to <root>/data/state/ipc_queue/pending.json (+34) and close_ib.json (+1 AAPL DEFERRED_STOP_LOSS retry_count 0),
  i.e. the repo-relative production location (StateStore _DEFAULT_ROOT = src/../data/state; notification_queue._NQ_STORE = StateStore()).
- The 34 written notifications match the production 10-22 run signature EXACTLY: 34/34 reproduced, 0 missing, 0 extra.
  All 34 come from two files: tests/test_exit_pipeline.py (31) and tests/test_exit_pipeline_ib.py (3). E.g.
  TestUpdateAllPositions::test_stop_loss_triggers_full_exit -> (EXIT SMART AAPL STOP_LOSS -70); test_exit_syncs_to_ib -> (EXIT IB AAPL
  TRAILING_STOP 50); test_ib_exit_failure_logged_not_blocking -> (EXIT IB AAPL 'IB EXIT FAILED ... retry queued') + close_ib item.
  Root cause: test_exit_pipeline's _isolate_close_queue patches close_queue._STORE only; notification_queue._NQ_STORE is never redirected.
- Guard: 0 production-write attempts, 0 prohibited imports, 0 network, 0 subprocesses. The 6 other files wrote nothing.
- Not reproduced here (guardrail: telegram/IB/daemon tests not run): close_ib/close_paper MANUAL_* items, signals/v4.json, portfolio/v4.json,
  sector.json and the log lines; their test origin rests on timing (same 19:40:23-19:41:51 window as the reproduced writes) + content.

## E4. Logs and DB
- logs/paper_trader_v4.log: exactly 374 timestamped lines dated 2026-10-22, all in 19:40:23,845-19:41:51,594 (first "Empty info for
  INVALID_XYZ_123", last "IB entry REJECTED: AAPL (status: Cancelled, orderId=53)"), 7 contain "1100"; plus 176 continuation lines
  (tracebacks) after them => ~550 physical lines. The 07-03 runs added 2,885 timestamped lines (14:18:40-14:41:18 local, 8-9 bursts).
- logs/telegram_daemon.log line 3671: "2026-10-22 19:40:37 [ERROR] Lock error for C:\Users\user\AppData\Local\Temp\pytest-of-user\
  pytest-16\popen-gw7\test_read_invalid_json0\invalid.json" (confirmed). Line 3670 (2026-07-03 14:39:59) is
  "...\Users\lacomax\...\pytest-of-lacomax\pytest-9\popen-gw0..." => the 07-03 runs happened on ANOTHER machine/user (lacomax) and reached
  this machine through OneDrive sync. pytest temp paths appear in this log on 42 distinct days (2026-03-02 .. 05-13 as user, 07-03 as
  lacomax, 10-22 as user): the LOG leak is chronic, incl. while the bot was live.
- data/trading.db mtime 2026-05-27 14:04:39.06 +0200, no -wal/-shm => untouched (confirmed). data/paper_trading_v4.json also 05-27.
- Impact qualifiers (read-only grep): signals/v4.json is read by Telegram /signals (src/telegram/commands_market.py:487-509) and the dashboard
  (scripts/serve_dashboard.py:579) => fake TSLA signal visible until the next scan. portfolio/v4.json is a SHADOW write only
  (src/paper_trading/state_manager.py:38-44 "Readers still use the legacy file") => low impact; a prior version existed (backup 2026-04-27).

## Guardrail check (end)
- tripwire diff (production data/** + logs/**, 1,438 entries, stat + sha256): RESULT UNCHANGED (tripwire_diff.out.txt).
- `git -C <repo> status --porcelain`: empty, exit 0. No files under src/ or tests/ newer than the pre-run snapshot (no .pyc).

## Verdict
CONFIRMED (reran=true). Every number reproduces; the mechanism was reproduced causally (34/34 signature) without touching production;
"all 306 sent on next start" holds on the real queue code (no age filter, no purge path, 0 format errors). Refinements:
(1) the 24 h DEFERRED window is per-run only in a clean queue (dedup by symbol masked it on 10-22); (2) 07-03 runs were on another machine
(lacomax) via OneDrive => leaks cross machines; (3) 374 = timestamped records, ~550 physical lines; 07-03 added 2,885; (4) TTL guards are
fail-open on missing/naive timestamps; (5) nothing in close_* is live today; (6) portfolio/v4.json overwrite is shadow-only.

Status: COMPLETE

## Corrections after final review
- E3 re-run with only items existing at `now` (requested_at <= now; the first version counted future-dated 10-22 items as fresh in the
  July scenarios — artifact, fixed in e3_ttl_replay.py/.out.txt): 30 min after the last 07-03 run: IB 4/4 + paper 3/3 live; at +2 h and
  +23 h only the AAPL DEFERRED_STOP_LOSS (1/4) remains live. Extra fail-open case: a FUTURE-dated requested_at is kept (fresh until
  its own time + TTL).
- lacomax corroboration: logs/paper_trader_v4.log has 64 timestamped 2026-07-03 lines with C:\Users\lacomax\AppData\Local\Temp\... paths
  (plus 382 traceback/16 yaml continuation lines); telegram_daemon.log 1 line. => the 07-03 runs ran under another Windows profile
  (lacomax), consistent with a second OneDrive-synced machine; phrased as "consistent with", not proven.
- Scratch locations outside work/: repo copy <scratchpad>/rc, pytest basetemp <scratchpad>/bt
  (<scratchpad> = C:/Users/user/AppData/Local/Temp/claude/C--Users-user-OneDrive-Dokumente-13-Claude-ai-Personal-Tradebot/20ca5cfc-99be-4486-b6ab-7a3076fe9f95/scratchpad).
