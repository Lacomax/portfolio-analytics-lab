# verify T1_tech section 3 (test suite writes into production state/logs) — code-reading lens

Verifier: verify/T1_tech/testleak_code · 2026-10-22 · READ-ONLY
Scripts + outputs: C:/Users/user/AppData/Local/Temp/claude/C--Users-user-OneDrive-Dokumente-13-Claude-ai-Personal-Tradebot/20ca5cfc-99be-4486-b6ab-7a3076fe9f95/scratchpad/recon/work/verify/T1_tech/testleak_code/
(q1_ipc_summary.py, q2_pending_breakdown.py, q3_format_phantoms.py + *.out.txt; log_block_0703.txt / log_block_1022.txt = copies of the test-written log blocks)

Status: COMPLETE. Verdict: CONFIRMED (reran = yes). Nuances below refine, none shrink the claim.

## Re-executed
- `find data logs -newermt 2026-10-22 -type f` (repo cwd): exactly 8 files, mtimes 19:40:24-19:41:51 local:
  cache/sector.json, signals/v4.json, ipc_queue/pending.json, close_paper.json, close_ib.json, logs/telegram_daemon.log,
  portfolio/v4.json, logs/paper_trader_v4.log. data/trading.db mtime 2026-05-27 14:04:39 (untouched; no -wal/-shm present).
- q1/q2 (base anaconda, -I, json.load only): pending.json = {"pending": 306, "sent": 100, "_schema_version": 1}.
  pending: 272 dated 2026-07-03 + 34 dated 2026-10-22 = 9 runs x 34 identical fixture payloads (07-03 at 12:18, 12:20, 12:22,
  12:25, 12:27, 12:29, 12:37, 12:39 UTC; 10-22 at 17:40 UTC). Symbols AAPL 225, MSFT 27, BTC-USD 18, TSLA 9, MES-FUT 9,
  MNQ-FUT 9, IBUS500-CFD 9. Types EXIT 189, PARTIAL_EXIT 117. 26 distinct payloads ignoring timestamps.
  sent: 100 real notifications 2026-05-22..05-27 (sent list is trimmed to 100).
  close_ib: 7 items = AAPL x5 (1 DEFERRED_STOP_LOSS 07-03 12:18:50 retry_count 0; MANUAL_TELEGRAM / MANUAL_TELEGRAM_ALL 07-03
  12:39:56 and 10-22 17:40:35) + NVDA x2 (MANUAL_TELEGRAM_ALL). close_paper: 6 AAPL (conservative/carver). portfolio/v4.json =
  fixture (only HYBRID, equity 10,100). signals/v4.json = fixture TSLA (_cache_time 1745500000). sector.json: real May entries
  partially overwritten (11 US keys re-stamped 2026-10-22 17:40 UTC).
- Log: logs/paper_trader_v4.log has 374 lines timestamped 2026-10-22 (19:40:23-19:41:51) — matches the claim. Physical lines
  appended by that run = 555 (374 + 5 frozen-clock lines stamped 2026-01-15 11:30:00 + 176 traceback continuation lines).
  07-03 block = 4,160 physical lines (2,885 stamped 07-03 + 40 stamped 2026-01-15 + 1,235 continuation).
- telegram_daemon.log: 2026-10-22 19:40:37 line with `...\pytest-of-user\pytest-16\popen-gw7\test_read_invalid_json0\invalid.json`
  (confirmed); 478 pytest-of-* lines in total since 2026-03-02 => log contamination is long-standing (also while the daemon was live).

## Code paths verified
- src/utils/notification_queue.py:29 `_NQ_STORE = StateStore()` (module level); src/persistence/store.py:69
  `_DEFAULT_ROOT = Path(__file__).parent.parent.parent / "data" / "state"` => resolves to the repo regardless of cwd
  (q3 printed _NQ_STORE.root = ...\Personal\Tradebot\data\state with cwd = scratch dir).
- notification_queue.py:175-189 get_pending_notifications(): returns ALL pending, moves them to sent, no age filter. CONFIRMED.
  The only 1 h TTL is for the separate `unsent` retry queue (lines 39-40, 101-151) — T1's earlier "unsent notifications have a
  1 h TTL" is about that queue, not pending.
- Only caller in production: src/telegram/scheduler.py:88-101 (sends every item via bot._send_with_retry; on failure persists
  to `unsent`). Scheduled unconditionally in telegram_daemon.py:1031-1037, first check after 10 s, then every 30 s
  (config.yaml:744-745). No startup purge: telegram_daemon.py has no pending/stale/purge logic (grep); line 1123
  `drop_pending_updates=True` concerns Telegram's inbound update queue. daemon_watchdog.py has no queue cleanup (grep).
  add_notification() trims only `sent`, never `pending` (lines 163-168).
- q3 (tradebot env, -I, cwd scratch, ONLY the pure format_notification_message): 306/306 phantom items format without
  raising (an exception would abort the send loop and silently drop the rest). Sample: "🟢 EXIT LONG | SMART [US] AAPL
  P&L: $+100.00 (+6.7%) Hold: 1h 0m Target (14:18)". => On next telegram_daemon start all 306 are dispatched within ~10 s;
  delivery of each is subject only to Telegram flood control (RetryAfter honoured, 3 attempts, then 1 h `unsent` retry).
- close_ib TTL: paper_trader_v4.py:1514-1531 (3600 s unless "DEFERRED_" in reason -> 86400 s). CONFIRMED.
  exit_pipeline.py:1358-1377 is the close_paper guard (1 h for all), not close_ib.
- Leak mechanisms (the "why"):
  * close_ib/close_paper: tests/test_telegram_commands_actions.py test_cmd_close_single_ib / test_cmd_close_all_ib patch
    `src.telegram.commands_actions.PROJECT_ROOT` (the documented fix, docs/BUG_PREVENTION.md #127 = CLAUDE.md top-15 #10), but
    since v3.133.0 `_locked_json_update` -> close_queue.transact_ib_close_requests -> module-level `close_queue._STORE`
    (default root) => the PROJECT_ROOT patch no longer isolates. Same tests, same symbols (AAPL 10, NVDA 3) as the #127 incident.
  * IB EXIT FAILED notification + DEFERRED_STOP_LOSS: tests/test_exit_pipeline_ib.py::test_ib_exit_failure_logged_not_blocking
    calls ExitPipeline._sync_ib_exit unpatched -> add_exit_notification + _queue_ib_close_request (exit_pipeline.py:243-255).
  * logs: paper_trader_v4.py:106-144 attaches a RotatingFileHandler("logs/paper_trader_v4.log", cwd-relative) to the ROOT
    logger at import time; telegram_daemon.py:174-208 does the same for logs/telegram_daemon.log (absolute). Any test importing
    these modules streams its log records into production logs.
  * tests/conftest.py has no autouse isolation fixture (only per-test monkeypatches in some files).

## Nuances / where the claim is overstated or incomplete
1. 24 h DEFERRED window "after any test run": there are TWO writer paths into close_ib.
   (a) Telegram /close -> commands_actions._locked_json_update -> close_queue.transact_ib_close_requests: NO dedup -> that is
       why close_ib.json holds 5 AAPL items (MANUAL duplicates from each full-suite run).
   (b) exit_pipeline._queue_ib_close_request / re-queue path -> append_ib_close_requests: dedups by symbol
       (close_queue.py:101-129). With AAPL already queued, the 10-22 run added NO new DEFERRED_STOP_LOSS (only MANUAL, 1 h TTL). A fresh 24 h DEFERRED phantom only
   appears when the queue had no AAPL entry at test time (e.g. after a live bot drained it). Conversely a DEFERRED item processed
   while the market is closed gets requested_at refreshed (paper_trader_v4.py:1555-1558), so it can outlive 24 h.
2. close_ib is only drained when IB is connected (paper_trader_v4.py:1837-1838, 2284-2285): paper-only runs never consume it.
3. Risk is larger than "restart within 1 h": when the bot is RUNNING with IB connected, close_ib is polled every 10 s and
   close_paper every cycle — a test run during live operation gets phantoms acted on immediately. flatten_position on a
   non-held symbol returns (False, "... not found in IB portfolio") (ib_executor.py:270-271) -> re-queued as DEFERRED up to 5
   retries + "IB CLOSE" SYSTEM Telegram messages + final "FAILED to close ... Manual intervention required" (exactly incident #127).
   close_paper portfolio keys are lowercase (paper_trader_v4.py:530-538) so phantom "AAPL conservative/carver" closes WOULD close
   a real paper AAPL position if held and < 1 h old.
4. Cross-device vector: the entire 07-03 block was written by pytest under another Windows profile/device (`lacomax`) syncing the
   same OneDrive folder (evidence = user-profile paths + old repo path, not a hostname) (user `lacomax`, old repo path
   `...\13_Claude.ai\tradebot`; 462 lacomax path lines, 0 user in the 07-03 block; telegram_daemon.log 07-03 14:39:59 line is
   pytest-of-lacomax) and reached this laptop via OneDrive sync. So test runs on any OneDrive-synced machine pollute the bot's state.
5. Extra (outside the claim, not traced to a specific test): the 10-22 test block contains genuine OS-level connection refusals to
   127.0.0.1:7497 (`ConnectionRefusedError(22, 'Der Remotecomputer hat die Netzwerkverbindung abgelehnt', None, 1225, None)`,
   "Failed to connect after 5 rounds (tried client_ids 1-6) ... (host=127.0.0.1, port=7497)"), i.e. some test drives the real
   IBKRConnector against the local TWS port. The 127.0.0.1:7462 IBC lines (socket timeout / refused / network unreachable /
   empty response in the same millisecond) look MOCKED, so only real 7497 attempts are claimed. An isolation fixture limited to
   StateStore root + log dir would not stop real TWS connection attempts.
6. Bug numbering: docs/BUG_PREVENTION.md section 10 is "Partial Exit Tracking"; the relevant rule is section 127 ("Test File I/O
   Isolation"), listed as #10 in CLAUDE.md's Top-15. Its fix (patch PROJECT_ROOT) is still present in the tests but was made
   ineffective by the v3.133.0 StateStore migration (module-level close_queue._STORE / notification_queue._NQ_STORE).
7. No other purge path: paper_trader_v4 periodic cleanup (l.2253-2268 -> state_manager.cleanup_old_data l.1574+) trims
   trades_history / correlation cache only; the only StateStore.delete caller in src/scripts/root is heartbeats.py
   (namespace "heartbeat"). Phrasing: all 306 are DISPATCHED starting ~10 s after telegram_daemon start; delivery of each is
   subject to Telegram flood control (RetryAfter: 3 tries, then `unsent` with 1 h TTL), so a few could still drop.

Guardrail: `git status --porcelain` empty before and after; `find data logs -newermt '2026-10-22 19:42'` empty after my runs.
