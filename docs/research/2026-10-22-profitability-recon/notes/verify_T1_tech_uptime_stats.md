# verify_T1_tech_uptime_stats — adversarial check (statistics lens) of T1 claim "69.0% uptime; 90.6% of gap time = Modern Standby; WU reboots 05-16/05-27; final stop = non-restart"

Status: DONE — verdict WEAKENED (all numbers reproduce exactly; three interpretive overstatements)
Work dir: C:/Users/user/AppData/Local/Temp/claude/C--Users-user-OneDrive-Dokumente-13-Claude-ai-Personal-Tradebot/20ca5cfc-99be-4486-b6ab-7a3076fe9f95/scratchpad/recon/work/verify/T1_tech/uptime_stats/
Originals copied unchanged first: decisions_uptime_ORIG.py, standby_overlap_ORIG.py, gap_exits_ORIG.py, power_events_T1.csv (+ power_events.csv copy so the ORIG script finds it in CWD)
Python: "C:/Users/user/anaconda3/envs/tradebot/python.exe" -I

## Log
1. REPRODUCED (byte-identical, ignoring SQL timing lines): `cd uptime_stats && python -I decisions_uptime_ORIG.py`
   (rerun_decisions_uptime_ORIG.txt: 24,932 snaps, 28.82 d, median 67 s, 48 gaps>15min = 214.7 h, uptime 69.0%),
   `python -I standby_overlap_ORIG.py` (967 sessions, 142.3 h, 153.9 h gap, 139.5 h overlap = 90.6%),
   `python -I gap_exits_ORIG.py` (30 post-gap exits -486.94; 305 across-gap -5,662.82). All identical to T1 outputs.
2. Re-exported the event log myself (PowerShell Get-WinEvent, System, Id 506,507,42,107,1074,6005,6006,6008,41,
   2026-05-01..05-29) -> power_events_mine.csv (1987 rows). All 1976 T1 rows present; mine adds 11 events on 05-28.
   Oldest System record 2026-05-11 11:56:33 UTC (earlier rolled over). ZERO Kernel-Power 41 / EventLog 6008
   (no unexpected shutdown / power loss) in 05-11..05-28.
3. 1074 messages (German UI): 05-16 14:50:47 UTC restart initiated by MoNotificationUx.exe "auf Anforderung des
   Benutzers HP_OMEN\user" (= user clicked restart in the WU notification), then 2x TrustedInstaller (SYSTEM).
   05-27 14:26:16 UTC restart by MoUsoCoreWorker.exe as NT-AUTORITAET\SYSTEM (automatic WU, "Service Pack (geplant)"),
   then 2x TrustedInstaller 14:29:34, 14:30:18. 05-27 18:01:50 UTC: user user "Ausschalten" via Start menu
   (StartMenuExperienceHost) -> sleep 18:01:54 -> wake 05-28 10:56:38 (Power-Troubleshooter). => user was at the
   machine after the WU reboot and did not restart the bot.
   Hibernate on 05-17: 09:33:39->10:46:49 UTC ("Standby Battery Budget Exceeded", on battery) and 11:18:26->11:19:43.
   NOTE: Kernel-Power 107 TimeCreated is ~3 s after 42 and is NOT the wake time; Power-Troubleshooter Id 1 has the
   true sleep/wake times.
4. 506/507 reasons (ms_events_reasons.csv, 1951 events 05-11..05-28): entries Lid 873, 16777220 67, Idle Timeout 25,
   others 11; exits Input Mouse 874, 16777220 67, Touchpad 12, Lid 9, Power Button 2, Keyboard 1, ...
5. alt_specs.py (`cd uptime_stats && python -I alt_specs.py > alt_specs.out.txt`, 16 s). Results:
   - Uptime by proxy x threshold (T1 window 04-28 16:19 -> 05-27 12:04 UTC): CONSERVATIVE snaps 58.2/66.1/69.0/70.1/70.3%
     for gaps >5/10/15/30/60 min; any-portfolio snaps identical; decisions-minutes 63.5/69.7/69.8/70.0/70.2%; signals scan
     ts 49.8/60.8/67.5/69.8/70.0%. => 69% is ROBUST for thresholds >= 15 min (67.5-70.3% across 3 independent proxies);
     below 15 min it falls (5-15 min intervals = 74.8 h, but contain only ~0.5 h of standby: slow scans, not sleep).
   - Window variants: end at log end 68.7%; pre-event-log part (04-28..05-11) 80.4%; event-log part (05-11..05-27) 59.7%.
   - Calendar masks: weekdays 81.5%; weekday 07-20 UTC (EU+US cash) 84.0%; EU 07:00-15:30 82.1%; US 13:30-20:00 84.1%;
     weekend (Sat+Sun UTC) 36.3%. 122.3 of 214.7 h downtime (57%) is on weekends.
   - Daily: median day 94.4% up, 10/30 days < 50% (05-09/10, 05-16/17, 05-23..27: 0/17/1/2/8%). Bimodal. lag-1 autocorr
     of daily downtime +0.64 -> AR(1) N_eff ~6.5 days. Circular block bootstrap 95% CI of uptime: block 1 d [54.0, 82.4]%,
     3 d [48.2, 87.1]%, 7 d [47.9, 85.2]%. => 69.0% is an exact census of this window, but as a 'typical uptime' it is
     very imprecise.
   - Gap count: 48 gaps -> 47 episodes (two gaps share an endpoint), 36 if wakes <= 5 min merged, 32 (<= 15 min), 27
     (<= 60 min); long (>= 6 h) episodes 6-11. '48' overstates independent episodes.
   - Standby overlap: pairing anomalies negligible (2 overwritten 506, 1 orphan 507; first-506 pairing same 142.3 h);
     + hibernate -> 91.4%. Threshold >5/10/15/30/60 min: 70.0/82.6/90.6/92.6/92.6%. Per-gap (n=32): 19 gaps >= 90%
     standby, 1 in 50-90%, 12 < 50% (unweighted mean 60.4%, median 93.1%) -> time-weighted share is driven by ~10 long
     episodes. Cluster bootstrap over gaps: 95% CI [81.7, 97.9]%. Excl. the 05-16 WU-reboot gap: 95.2%.
     Reverse: 98.0% of standby time lies inside bot gaps (mechanistic consistency).
     NULL: standby pattern circularly shifted by whole days k=1..15: mean 34.4%, max 61.6%; 500 random shifts: mean 38.0%,
     p99 83.3%, max 86.5% (observed 90.6% > all 500 -> p < 0.002, but the chance tail is high because both series are
     concentrated in a few long blocks).
   - Non-standby gap time: 05-15 09:54->12:03 UTC (2.2 h, weekday, 0 standby, no reboot) and 05-16 gap residual 7.4 h
     awake-without-bot after the user-initiated WU reboot (bot restarted only 05-17 19:49 UTC, ~29 h later).
   - ENTRY REASON of standby time inside gaps (episode = chain of sessions re-entered within 5 s): Idle Timeout 70.2 h
     (50.3%), Lid 68.3 h (49.0%), other 1.0 h. => only ~half of the standby downtime is idle-timer driven; the other half
     began with a lid close, which STANDBYIDLE / SetThreadExecutionState do not prevent.
   - The 05-26 10:47 -> 05-27 14:26 standby episode (Idle Timeout, 9 sessions) ends with exit code 16777229 at 14:26 =
     the minute of the MoUsoCoreWorker 1074 (WU woke the machine and restarted it).
6. alt_specs2.py (`python -I alt_specs2.py > alt_specs2.out.txt`):
   - 11 of the 12 low-overlap gaps are 15-23 min weekday gaps at 07:14-07:37, 13:31-14:35, 15:12-15:45, 17:07-17:42 UTC
     (market opens/closes) with 0 standby = slow scans of a live daemon (3.3 h), not downtime. The 12th: 05-15
     09:54->12:03 UTC (2.2 h, awake, no snapshots/decisions/signals inside) ended 5 min before commit 84cb4f4
     (12:08 UTC, reconcile fix v3.138.1) = development stop.
   - Decomposition of the 153.9 h event-log-window gap time: Modern Standby 139.5 h (90.6%), hibernate 1.2 h, awake
     without bot after the 05-16 WU reboot 7.4 h, dev stop 2.2 h, slow scans 3.3 h, rest ~0.3 h.
   - The bot ran 57 snapshots (05-27 03:52:39-04:47:10 UTC) INSIDE a 506->507 session (entry code 16777224) =
     maintenance phase: Modern Standby does not always suspend the bot (consistent with T1's 2.8 h standby-not-in-gap).
   - Weekday 07-20 UTC uptime by ISO week: W18 94.4%, W19 96.4%, W20 92.8%, W21 95.5%, W22 (05-25..05-27) 1.7%.
7. pnl_by_week.out.txt: net P&L by exit ISO week: W16 +747, W17 -2,389, W18 -608, W19 -1,925, W20 -1,812, W21 -2,051,
   W22 -94 (4 trades). Weeks 18-21 (93-96% market-hours uptime) = -6,397 net = 79% of the -8,133 loss.
8. Log + autostart (read-only): main log 05-27 lines only at local hours 05/06/14/16 (93/190/53/58); suspended after
   14:04:40 local "Batch fetching 201 symbols (0 cached)", resumed 16:26:18.991 local, last line 16:26:23.959 local
   (14:26:23 UTC) "No data from Yahoo for 1COV.DE" after "Batch fetch completed: 199/201". 0 lines matching
   database is locked|OperationalError|sqlite and 0 Traceback/CRITICAL on 05-27. paper_trader_v4_stderr.log is
   OneDrive cloud-only ("Der Clouddateianbieter wird nicht ausgefuehrt") -> CONTENT NOT CHECKED; its LastWriteTime is
   2026-05-27 16:26:23 local; telegram_daemon_stderr.log 16:26:17 local -> both daemons stopped within 7 s of the
   16:26:16 local WU restart request. The main log now also holds pytest lines from 07-03 and 10-22 (unittest.mock
   tracebacks: tests leak into the production log), so "log ends 05-27" holds for production lines only.
   Autostart TODAY: 0 of 215 scheduled tasks match python|IBC|TWS|Jts|trader|telegram|watchdog|tradebot|dashboard;
   both Startup folders contain only desktop.ini; HKCU/HKLM Run/RunOnce have no trading entries; TaskScheduler
   operational log disabled (no May history). May evidence (natural experiment): user logon (Winlogon 7001) 05-16
   15:01 UTC, 6 min after the WU reboot, yet first snapshot after the gap is 05-17 19:49:11 UTC -> no boot/logon
   autostart in May either. Repo grep (all files, and *.py/bat/ps1/cmd/yaml/toml/md): 0 matches for
   SetThreadExecutionState|ES_SYSTEM_REQUIRED|wakepy|PowerSetRequest|powercfg.
   powercfg today: only S0 low-power idle (network connected) + hibernate + fast startup; STANDBYIDLE and VIDEOIDLE
   300 s AC / 180 s DC. LIDACTION is hidden on this scheme (not queried further: would need an attribute change).
   After the 05-27 reboot: idle-timeout standby 14:36 UTC; user woke it 17:36:22 (touchpad), logon 17:36:30, powered
   off from the Start menu 18:01:50 (1074 StartMenuExperienceHost, user user); logon again 05-28 10:56:39. No commits
   05-21 -> 07-03; v3.141.0 post-mortem shipped 07-03 without restarting the bot. Memory note
   project_profitability_audit_2026_10.md: "Bot parked since 2026-05-27 over poor profitability".

## Verdict: WEAKENED (numbers CONFIRMED, interpretation overstated)
Confirmed by re-execution: 69.0% uptime / 48 gaps / 214.7 h; 90.6% (139.5/153.9 h) standby overlap, 967 sessions,
142.3 h; WU reboots 05-16 and 05-27; bot killed mid-scan 14:26 UTC on 05-27; no autostart / keep-awake; no crash
signature, 0 sqlite errors in the main log. Robust to proxy (67.5-70.3%), threshold >= 15 min (69.0-70.3%; overlap
90.6-92.6%), pairing (+hibernate 91.4%); overlap far above chance (day-shift null mean 34%, max 62%; 500 random shifts
max 86.5%; gap-cluster bootstrap 95% CI 81.7-97.9%).
Weakened on:
 (a) Fragility of "69%": bimodal census (median day 94%, 10/30 days < 50%), daily lag-1 autocorr 0.64, N_eff ~6.5
     days, block-bootstrap 95% CI ~48-87%. 57% of downtime on weekends; weekday EU+US session uptime 84.0% overall and
     93-96% in weeks 18-21 vs 1.7% in the final week (05-25..05-27, Pentecost). 79% of the net loss came in the 93-96%
     uptime weeks -> downtime does not explain the losses; "31% downtime invalidates the paper evaluation" is overstated.
 (b) Mechanism: only 50.3% of the standby-in-gap time began with an Idle Timeout; 49.0% began with a LID CLOSE.
     STANDBYIDLE (300/180 s) and a SetThreadExecutionState call address at most the idle half. "967 sessions" is mostly
     lid-closed/mouse-input flapping (~35 episodes, 12 >= 1 h). 0.8% hibernate on battery (05-17).
 (c) "Five-month stop": not a crash and literally a non-restart, but the owner logged on at 17:36 UTC the same day and
     powered off without restarting, logged on again 05-28, shipped a post-mortem on 07-03 without restarting, and the
     memory records it as parked over poor profitability. Missing autostart explains why it did not come back at
     14:31 UTC on 05-27, not the five months. SetThreadExecutionState is unrelated to restarts.
 Unverified: stderr log content (cloud-only); May-time power settings (read today); exact LIDACTION value.
9. Guardrail: git status --porcelain on the repo = empty (0 lines). No repo files modified.
