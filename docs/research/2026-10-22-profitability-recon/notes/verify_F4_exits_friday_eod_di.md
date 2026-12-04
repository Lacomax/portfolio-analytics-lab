# verify F4_exits — calendar exits claim (FRIDAY_CLOSE / EOD_CLOSE), data-integrity lens

Verifier: adversarial, data-integrity lens. Started 2026-10-22 ~22:58 local. Status: COMPLETE (verdict WEAKENED, see end).
Claim under test (F4_exits): "FRIDAY_CLOSE cut winners that kept running and saved the weekend gap on losers; 18% of those
positions were re-bought within days. EOD_CLOSE sold near the low with no multi-day effect. Net replay effect of both rules is about 0."
Work dir: C:/Users/user/AppData/Local/Temp/claude/C--Users-user-OneDrive-Dokumente-13-Claude-ai-Personal-Tradebot/20ca5cfc-99be-4486-b6ab-7a3076fe9f95/scratchpad/recon/work/verify/F4_exits/friday_eod_di/
Copied from work/F4_exits/: f4_common.py, f4_part2.py, f4_replay.py, f4_prep.py, f4_params.py, config_window_0a877be.yaml.
Only edit: f4_common.W -> the verify dir. F4's original outputs copied to ./orig/ for diffing.
Python: "C:/Users/user/anaconda3/envs/tradebot/python.exe" -B <script>, cwd = work dir.

## Progress log
### Step 1. Re-execution (exact copies, only W changed) — REPRODUCES EXACTLY
- Ran from the verify dir: f4_part2.py > f4_part2.log (16 s); f4_prep.py > f4_prep.log; f4_params.py (cwd = repo for `src` import,
  PYTHONPATH = verify dir) > f4_params.log; f4_replay.py > f4_replay.log. All rc=0, empty stderr.
- `diff --strip-trailing-cr` vs F4 originals: f4_part2.log, f4_prep.log, f4_params.log, f4_replay.log, replay_famA_summary.csv all
  IDENTICAL. Every number in the claim's evidence line reproduces (FRIDAY winners ex5 +1.69 [+0.41,+3.07]; losers gap -0.58
  [-1.22,-0.04]; churn 31/173; EOD gap +1.08 [+0.08,+2.31]; EOD fr3 -0.19 [-1.52,+0.95]; NO_FRIDAY -0.039; mix TRAILING 0.50->0.59).

### Step 2. Label / timing probes (v_probe1.py -> v_probe1.log, v_probe2.py -> v_probe2.log)
- Labels: all 173 FRIDAY_CLOSE and 82 EOD_CLOSE raw labels are "LABEL (detail)"; no other raw label mentions Friday/weekend/EOD.
  No exact or (portfolio,symbol,entry) duplicate trade rows.
- FRIDAY_CLOSE details all say "after 15:30 <tz>" (EU 69, US 46, UK 31, AU 20, NO 6, SE 1) although the window config sets EU 17:00 /
  UK 16:00 / JP 14:30: code fact — exit_pipeline passes the `stocks` sub-dict and trading_calendar.py:1284 does `.get("stocks", {})`
  on it again, so every market falls back to 15:30 local. (The replay's 15:30-for-all rule therefore matches live.)
- Exit Fridays: only SIX weekends carry all 173 FRIDAY_CLOSE rows: 04-17 (27), 04-24 (37), 05-01 (22), 05-08 (13), 05-15 (35), 05-22 (39).
  65.3% entered the same local Friday (entry date == exit date) — reproduces.
- Anchor lag (exit_ts minus end of anchor bar): US ~2-5 min (bars at :30), but EU/UK/APAC ~31-35 min (bars on the hour, exits at
  15:3x) -> for non-US rows the half hour before the exit (part of the realized trade, which decides winner/loser) sits inside fr0..fr5.
- EOD composition: 16 rows carry non-(-2%) details: "Market closed (US)" 9 rows on 3 dates (04-16, 04-23, 04-28; exits ~20:02 ET, hours
  after the close) and "JP closes 08:00" 7 rows on 4 dates (6 of them on FRIDAYS 04-17, 05-08, 05-22 = the de-facto JP weekend close,
  because the bot thinks TSE closes 15:00 JST and the 15:30 Friday rule never fires there). 2 of the 16 have gross <= -2%. The other 66
  rows (incl. "Market closed (EU)" 3, "US closes 22:00" 4, "NO closes 16:20" 13) all have gross in [-6.93, -2.07] = the -2% path.
  -> The claim's "14 EOD rows were whole-book batch closes" (two events) is really 16 rows over 7 dates; 14 = rows with gross > -2%.

### Step 3. Friday cells under alternative specs (v_friday.py -> v_friday.log; per-row v_friday_forward.parquet)
- Winners-at-exit ex5 +1.69: robust to the anchor overlap (anchor = close of the exit bar +1.62; anchor = exit-session close +1.60),
  5/6 Fridays > 0, leave-one-Friday-out min +1.23. BUT: 93 rows are only 47 unique (symbol, direction, Friday) paths -> dedup mean
  +1.61 with ucl CI [-0.10,+3.62]; bar-based winner classification (82% agreement with DB) gives n=108, +1.16 [-0.19,+2.59];
  the top-10 rows (~6 unique paths: NET 05-22 +24.4, IFX.DE 04-17 +16.0 x2, NESTE.HE +14.8, CRM 05-22 +14.2 x2, AUTO.OL, SPM.MI)
  carry +1.44 of the +1.69; the other 83 rows average +0.28. NET (gross at exit +0.007%) is a "winner" by a hair.
- Losers-at-exit weekend gap -0.58: 5/6 Fridays < 0, LOO min/max -0.64/-0.47, BUT dedup (45 paths) -0.38 [-1.17,+0.27] and
  bar-based classification -0.39 [-0.96,+0.13]; by venue it is non-US only (-0.99) and UK on 05-22 shows -10.04 (3 rows).
- DATA DEFECT FOUND: LLOY.L 1h bar 2026-05-26 08:00 BST has open 84.64 (vol 0; high 101.25, close 101.175; prior close 99.92; 1d
  open 101.18) -> a bad opening tick. F4's gap_next_open = O1/C0-1 = -15.29% for the two LLOY.L Friday losers (CONSERVATIVE id 1814,
  MAX id 1823). These 2 rows alone contribute -0.38 of the -0.58 losers' mean.

### Step 4. Daily-bar re-specification (v_daily.py -> v_daily.log; v_daily_forward.parquet)
Same rows, sessions from 1d bars (exchange-local dates), forward returns from the exit-day close; raw (split-adj close_raw/open_raw)
and dividend-adjusted (1d adj). Flags 1h-vs-1d level gaps > 1%.
- FRIDAY winners ex5: daily raw +1.57 [ucl +0.32,+2.91], div-adj +1.80 [+0.58,+3.14], dedup (47 paths) +1.72 [+0.14,+3.68],
  exit-date-cluster (G=6) [+0.37,+3.57]  -> the "winners kept running" cell SURVIVES the data re-spec (still beta=1, 6 weekends,
  ~6 paths carry most of it).
- FRIDAY losers weekend gap: daily raw -0.21 [-0.50,+0.15], div-adj -0.18 [-0.48,+0.18], dedup -0.04 [-0.44,+0.38]
  -> the "saved the weekend gap on losers" cell does NOT survive: F4's -0.58 [-1.22,-0.04] rests on the LLOY.L bad tick
  (1h gap -15.29 vs daily +1.61 for ids 1814/1823). Dividends inside the gap: 2 rows only (negligible).
- EOD next-open gap: daily +1.08 [+0.06,+2.35] (exit-date clusters, G=21: [+0.11,+2.45]); clean -2%-path subset (66 rows, Mon-Thu,
  non-batch details) +1.17 [ucl -0.03,+2.65]; dedup (36 paths) +0.75 [+0.04,+1.75]; medians +0.22 (all) / 0.00 (clean). One
  stock-day, AUTO.OL 2026-04-22 (5 portfolio copies, gross -6.9% at exit, next open +12.6%, 1h and 1d agree), carries ~0.76 of +1.08.
- EOD +3 sessions: F4 -0.19 [-1.52,+0.95] vs daily div-adj +0.33 [-1.05,+1.52]; clean +0.72 [-0.87,+2.09]: sign flips with the
  anchor/data choice, CI spans 0 under every spec -> "no multi-day effect established" stands.
- Other data issues found: 7267.T 1h file is missing the 2026-04-20 session (F4's "next session" for 3 rows is 04-21; k=1/3/5 off
  by one session); 1h first-bar opens for ~10 EU names on 2026-04-20 are 1.3-2.8% above the 1d open (unresolved which is right).

### Step 5. Replay contrasts with bad opening ticks repaired (v_replay_fix.py -> v_replay_fix.log; v_replay_fix.parquet)
Exec'd F4's own f4_replay.py setup + simulate() (unchanged); as-is results equal F4 exactly. Repair rule: bar open deviating > 5%
from BOTH the prior close and the same bar's close -> open := close (low/high clipped likewise). 79 bars / 44 family-A trades flagged
(the rule also catches some real US earnings gaps, but US/EU/APAC contrasts are unchanged by the repair; only UK moves).
LSE 08:00 BST opening bars carry repeated bad opens: GLEN.L 05-20 (478 vs 561/565), 05-28, 06-01, 06-03; RIO.L 05-27/05-28/06-01/06-05;
LLOY.L 05-26 (84.6 vs 99.9/101.2).
- NO_FRIDAY - BASE: as-is -0.039 [-0.166,+0.077] -> repaired +0.019 [-0.059,+0.110]
- NO_CALENDAR - BASE: as-is -0.116 [-0.303,+0.049] -> repaired +0.014 [-0.084,+0.123]; UK: -1.937 -> +0.425 (n=31)
- NO_EOD: -0.008 unchanged.
- The four UK trades driving it: GLEN.L ids 1623/1625 (NO_CALENDAR stopped at -18.6% on a bad open; repaired +4.0) and LLOY.L
  1814/1823 (-14.9% -> +1.0/+1.4).
- Trades whose BASE replay exit is FRIDAY_CLOSE: 98; under NO_FRIDAY they exit TRAILING 52, STOP_LOSS 19, EOD 15, TIME 9, TARGET 3;
  NO_FRIDAY - BASE on them: as-is -0.224 [-0.937,+0.463], repaired +0.111 [-0.323,+0.628].
- Family A has live FRIDAY_CLOSE legs only on 05-01 (19), 05-08 (13), 05-15 (35), 05-22 (39); the 04-17 / 04-24 weekends of Part 2
  are absent. Part-2 winners' ex5 restricted to those 4 Fridays is still positive (~+2.1), so the reconciliation is sample-consistent.
=> "Net replay effect ~0" SURVIVES (even more cleanly after repair), but the published NO_FRIDAY -0.04 / NO_CALENDAR -0.12 and the
   "removing calendar rules hurts UK (-1.9 pp)" attribution are bad-tick artifacts.

### Step 6. Final checks (v_final.py -> v_final.log)
- Friday losers' weekend gap in F4's OWN 1h spec with only the LLOY.L O1 replaced by its 1d open (gap -15.29 -> +1.28 on ids
  1814/1823): -0.16 [ucl -0.45,+0.17], Friday-cluster [-0.58,+0.65]  (F4: -0.58 [-1.22,-0.04]).
- EOD next-open gap leave-one-(symbol,date)-out: min +0.35 when AUTO.OL 2026-04-22 is dropped (max +1.16). Without that one
  stock-day (5 rows): +0.35 [ucl +0.05,+0.66], date-cluster [+0.08,+0.67], median +0.26. Direction holds, size ~1/3 of +1.08.
- Churn base rate (same-portfolio re-entry within 4 calendar days): FRIDAY_CLOSE 31/173 = 18% (re-entry lag 65-94 h = Mon/Tue);
  Mon-Thu non-forced exits 134/443 = 30% (TRAILING 35%, TARGET 34%, STOP_LOSS 16%); EOD 11%. -> 18% is BELOW the bot's normal
  re-entry rate; it is not Friday-specific churn.

## VERDICT: WEAKENED (re-ran: yes; every published number reproduces byte-for-byte)
Survives: FRIDAY winners-at-exit continuation (+1.6..+1.8 under anchor-shift / daily / dividend-adjusted / dedup specs; but 6 weekends,
~6 paths carry most of it, bar-based classification +1.16 [-0.19,+2.59] -> "indicative" is the right label); EOD "no multi-day effect"
(CI spans 0 under all specs); "net replay effect ~0" (even cleaner after repair: NO_FRIDAY +0.02, NO_CALENDAR +0.01).
Does not survive / overstated:
1. "saved the weekend gap on losers -0.58 [-1.22,-0.04]": a bad LSE opening tick (LLOY.L 2026-05-26 08:00 BST open 84.64 vs true ~101.2)
   supplies -0.38 of it; repaired -0.16 [-0.45,+0.17]; daily bars -0.21 [-0.50,+0.15]; dedup -0.04.
2. EOD "sold near the low" +1.08: ~0.73 of it is one stock-day (AUTO.OL 04-22, 5 portfolio copies); rest +0.35 [+0.05,+0.66].
3. "14 EOD rows = batch closes": 16 rows / 7 dates carry batch details (US "Market closed" 9 on 3 dates; "JP closes 08:00" 7 on 4 dates,
   6 of them on Fridays = the de-facto JP weekend close mislabelled EOD); 14 = rows with gross > -2%.
4. Replay NO_FRIDAY -0.04 / NO_CALENDAR -0.12 ("hurts UK -1.9 pp"): artifacts of bad LSE opening ticks (GLEN.L, LLOY.L) filling the
   no-calendar policies' stops at -15..-19%; repaired +0.02 / +0.01, UK +0.43.
5. "18% re-bought": true, but lower than the 30% re-entry base rate after ordinary Mon-Thu exits.
SYSTEMIC FLAG for other agents: the shared OHLCV 1h cache has bad opening-bar opens on LSE names (07:00 UTC bar; GLEN.L 05-20/05-28/
06-01/06-03, RIO.L 05-27/05-28/06-01/06-05, LLOY.L 05-26): any replay or gap statistic that fills/measures at UK bar opens is exposed.
Repair-rule caveat: the 5% bad-open rule also flags real US earnings gaps (FSLY, NET, ZS, MU, HUT...), but the per-venue contrast table
shows only UK moved between as-is and repaired (US/EU/APAC identical), so those false positives do not affect the calendar contrasts.
Non-blocking: EU 04-20 1h-vs-1d open differences touch only one losing Friday row (NWG.L) and leave the corrected losers' gap ~0;
beta=1 on the winners cell is a statistics-lens issue; 7267.T missing 04-20 session affects 3 rows.
Scripts/logs (all in work/verify/F4_exits/friday_eod_di/): f4_part2.py/.log, f4_prep.py/.log, f4_params.py/.log, f4_replay.py/.log
(exact copies), v_probe1.py/.log, v_probe2.py/.log, v_friday.py/.log, v_outliers.py/.log, v_daily.py/.log, v_replay_fix.py/.log,
v_final.py/.log. git status --porcelain: empty (checked twice).
