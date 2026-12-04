# Verify T1_tech — daemon uptime / Modern Standby / 05-27 stop (lens: data-integrity)

Verifier: verify_T1_tech_uptime_di · 2026-10-22 · READ-ONLY
Scripts (copies + my variants, all with outputs *.out.txt):
C:/Users/user/AppData/Local/Temp/claude/C--Users-user-OneDrive-Dokumente-13-Claude-ai-Personal-Tradebot/20ca5cfc-99be-4486-b6ab-7a3076fe9f95/scratchpad/recon/work/verify/T1_tech/uptime_di/
Python: "C:/Users/user/anaconda3/envs/tradebot/python.exe" -I <script> (cwd = that folder). DB opened mode=ro.

Claim under test (T1_tech section 6 + final addenda): 69.0 % uptime 04-28..05-27 (48 gaps >15 min = 214.7 h);
05-11..05-27: 90.6 % of gap time (139.5/153.9 h) overlaps Modern Standby (967 sessions, 142.3 h); WU reboots 05-16 and
05-27; 05-27 reboot killed the bot mid-scan at 14:26 UTC; no scheduled task / Startup / SetThreadExecutionState;
five-month stop = non-restart, not a crash; 0 sqlite errors that day.

## 1. Re-execution (exact reproduction)
- decisions_uptime.py -> rerun_decisions_uptime.out.txt: IDENTICAL to T1 output (ignoring timing lines): 24,932 snapshots,
  span 28.82 d, median cadence 67 s, 48 gaps >15 min = 214.7 h, uptime 69.0 %.
- standby_overlap.py -> rerun_standby_overlap.out.txt: identical (967 sessions, 142.3 h, 32 gaps 153.9 h, overlap 139.5 h = 90.6 %).
- gap_exits.py -> rerun_gap_exits.out.txt: identical (30 / 862 / 305 trades).
- power_events.csv == fresh re-export (Get-WinEvent same Ids, StartTime 05-11, EndTime 05-28; .ToUniversalTime()):
  1,976 rows, identical (time, Id) set (power_events_reexport.csv). No 6008/41 (unexpected shutdown) events 05-11..05-28.

## 2. Integrity checks that PASS
- Timestamps (u1_ts_integrity.py): snapshots/decisions/signals.timestamp/cash/position_events/trades all ISO '+00:00' (UTC);
  no naive or mixed offsets (signals.created_at is naive, unused). CONSERVATIVE snapshots: 24,932 rows, 24,932 distinct ts,
  string order == chronological == id order; all 5 portfolios share the same snapshot seconds (sym-diff 0-2 of 18,312).
- DB copy completeness: DB is WAL mode; production data/ has NO trading.db-wal/-shm, production trading.db mtime
  2026-05-27 14:04:39.06 local == copy; last snapshot 12:04:39 UTC. No survivorship loss from an un-checkpointed WAL.
- Timezone alignment: CSV 'utc' is true UTC (fresh ToUniversalTime() of the 05-27 1074 event = 14:26:16.9161249Z, same as CSV).
  Log is local CEST: log line 14:04:39.348 local "Batch fetching 201 symbols" right after the 12:04:39 UTC DB snapshot;
  heartbeat paper_v4.json mtime 14:04:39.30 local. Gap edges vs 506/507 (u5_alignment.py): for 22 union-gaps >60 min
  in the window, the bot stops 0-60 s after a 506 and resumes 0-68 s after a 507 in most cases; no ~7,200 s offsets.
- Alternative standby reconstructions (u4_standby_structure.py): T1 pairing / earliest-506 / boot-aware / merged<60 s /
  only sessions >=5 s all give 142.1-142.4 h and 90.6-90.7 % overlap; with union-of-activity gaps 92.6-92.7 %.
- 05-27 kill: 1074 by C:\windows\uus\AMD64\MoUsoCoreWorker.exe (SYSTEM, "Betriebssystem: Service Pack (geplant)") at
  14:26:16.916 UTC, 507 at 14:26:16.950 (WU woke the box), bot log resumes mid 4h batch fetch and ends 16:26:23,959 local
  (=14:26:23.959 UTC), Winlogon 7002 logoff 14:26:43, 6006 14:28:00, boots 14:28:38/14:30:13/14:31:05 (TrustedInstaller
  restarts 14:29:34, 14:30:18). paper_trader_v4_stderr.log mtime 16:26:23.96 local == last main-log line -> nothing
  (no traceback) written after it. Main log: 0 sqlite/OperationalError/locked/malformed lines on 05-27 (and 0 overall).
  The 2,885 (07-03) and 374 (10-22) later lines are pytest fixtures (0 "--- Cycle"/"Scan complete"/"Batch fetching").
- Autostart today: 215 scheduled tasks, 0 matching ibc|tws|jts|python|tradebot|paper_trader|daemon|watchdog|telegram|conda;
  both Startup folders hold only desktop.ini; HKCU/HKLM Run/RunOnce: no bot/IBC entry; no matching service.
  C:/IBC/"Start TWS (autorestart).xml" is the IBC sample template (Author "Your name", Enabled=false), not a registered task.
  Repo grep (py/bat/ps1/cmd/yaml/md/txt/toml, excl .git/data/logs): no SetThreadExecutionState/ES_*/wakepy/powercfg.
  powercfg /a: only S0 low-power idle (network connected) + hibernate + fast startup; STANDBYIDLE AC 0x12c / DC 0xb4.

## 3. Findings that WEAKEN the claim
(a) 90.6 % double-attributes post-reboot dead time to standby. The 05-16 11:32->05-17 19:49 gap (32.3 h) splits at the
    first 6006 (05-16 14:52:15 UTC): pre-reboot 3.33 h (3.30 h standby) | post-reboot 28.95 h in which the bot PROCESS
    DID NOT EXIST (killed by the 05-16 WU reboot, manual restart 05-17 19:49) — 20.37 h of it coincides with standby and
    is counted by T1 as "gap time spent in Modern Standby". Correct split of the 153.9 h:
    standby while the bot process existed 119.2 h = 77.4 %; WU reboot + no restart 28.9 h = 18.8 %; rest ~3.8 %.
    (union-of-activity gaps: 79.1 % standby-attributable).
(b) 1074 on 05-16 14:50:47 was MoNotificationUx.exe "auf Anforderung des Benutzers HP_OMEN\user" (the WU restart
    notification, user context), followed by TrustedInstaller restarts 14:53:37/14:54:20. Still a Windows Update reboot,
    but user-acknowledged/scheduled, not a silent forced one.
(c) "48 gaps": 20 of them (6.3 h) are NOT downtime — decisions/signals were logged inside with no silence >15 min
    (long scan cycles at 07 UTC EU open and 13-14 UTC US open; u6_gap_classes.py). Real silences: 28 gaps / 33 union gaps,
    208.2 h -> uptime 69.9 % (u3_activity_union.py). Uptime % itself is robust: 66.1 % (>10 min) .. 70.3 % (>60 min);
    calendar window 04-28 16:19..05-28 00:00 = 67.8 %; weekday 07-20 UTC = 84.0 %.
(d) "967 sessions" is an event-flapping artifact: 506->507 median 1.0 s, 507->506 median 0.016 s; 886 sessions <5 s
    total 0.25 h; 34 sessions >1 h carry 130.9 h, 15 sessions 15-60 min 9.65 h. Merged (<60 s) = 29 sessions.
(e) 506/507 is an imperfect standby proxy in both directions: the bot ran inside 506->507 sessions (165 snapshots,
    e.g. 05-27 03:52-04:47 UTC = 55 min inside the 03:52:05->12:04:05 session), and a real standby 05-11 ~12:55-13:56
    UTC (8x googledrivefs "Wake from sleep detected", Kernel-Power 566 session changes) has NO 506 (outside T1's window).
(f) Five-month stop = non-restart is true, but "nothing restarted it / no autostart" does not explain FIVE MONTHS:
    Winlogon 7001 user logon 05-27 17:36:30 UTC, Start-menu power-off by HP_OMEN\user 18:01:50 UTC (1074
    StartMenuExperienceHost), logon 05-28 10:56 UTC, v3.141.0 committed 07-03 14:46 local with pytest runs — no restart.
    It is an owner non-restart (decision or omission); autostart would only have covered the 05-27 reboot itself.
    Autostart state is TODAY's (TaskScheduler/Operational log disabled -> May state not provable).
(g) Out of the window's non-standby gap time, 05-15 09:54->12:03 UTC (2.15 h) had zero activity and no standby/sleep
    events (system awake; time sync at 10:07); it ends 4.5 min before commit 84cb4f4 "fix(reconcile): exclude IB_LIVE from
    cash invariant" (12:08 UTC) -> a bug/deploy outage, not standby.
(h) 28 % of all downtime (60.8 h, incl. the largest 43.9 h gap 05-09->05-11) precedes the retained event log
    (oldest System event 2026-05-11 11:56:33 UTC; log circular 20 MB, full) and is unattributed. T1 scopes the 90.6 % to
    05-11..05-27, which is correct, but the 69 % headline mixes attributed and unattributed downtime.

## 4. Two readings of the 153.9 h (both from u4_standby_structure.out.txt)
- Attribution of all gap time: standby while the process existed 119.2 h (77.4 %) | process dead after the 05-16 WU
  reboot until the manual restart 28.9 h (18.8 %) | other ~5.7 h (3.8 %: 05-15 deploy/bug outage 2.15 h, busy-scan
  snapshot gaps, 2 min awake before the 05-16 reboot).
- Live-process gaps only (153.9 - 28.95 = 124.95 h): standby = 119.2 / 124.95 = 95.4 %. => Standby IS the dominant
  cause of downtime while the bot process was running (stronger than 90.6 %, not weaker); the correction is that
  ~19 % of the event-log-window gap time is a reboot + non-restart, the same failure mode as the final stop.

## 5. "Nothing restarted it" also holds for May (not only today's config)
- After the 05-27 boots (14:28-14:31 UTC) the user logged on 05-27 17:36:30 UTC and 05-28 10:56 UTC (Winlogon 7001):
  no paper_trader_v4.log lines follow until the 07-03 pytest fixtures; DB/heartbeat mtimes stay 05-27 14:04:39 local.
  A boot/logon autostart of the bot would have produced log lines.
- 05-16: ~8.6 h of the 29 h post-reboot period was outside standby, no bot until the 05-17 19:49 restart.
- Not excluded: an IBC/TWS-only autostart (irrelevant to the bot process). The memory note "bot parked ... over poor
  profitability" was written in THIS session (originSessionId 20ca5cfc...) -> not independent evidence; not used.

## 6. Scope caveats
- "0 sqlite errors that day": verified on logs/paper_trader_v4.log only (394 lines on 05-27). paper_trader_v4_stderr.log
  and telegram_daemon_stderr.log: Permission denied (OneDrive placeholders). stderr mtime == last log line shows no
  traceback AFTER the kill; earlier stderr content that day is unverified.
- Autostart inventory is today's state (TaskScheduler/Operational log disabled).

## Guardrail
- `git -C ".../Personal/Tradebot" status --porcelain` -> empty, exit 0 (2026-10-22, end of verification).

## Progress log
- [x] re-runs  - [x] ts/dup/sort  - [x] union proxies  - [x] WAL  - [x] event log re-query  - [x] log/tz  - [x] autostart
- [x] powercfg - [x] advisor review - [x] final git status check

VERDICT: WEAKENED (numbers reproduce exactly; the 90.6 % join counts 20.4 h of post-reboot dead time as standby;
"48 gaps" includes 20 busy-scan gaps; 967 sessions is flapping; five-month stop = owner non-restart).
