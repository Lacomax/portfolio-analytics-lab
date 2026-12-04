# verify_S2_recon_latebars_di — adversarial data-integrity check of the S2 "late bars" claim

Status: FINAL — verdict CONFIRMED (reran), with scope/precision corrections below
Claim: Late bars are systematic on EU 4h: 83.9% of EU partial frames were fetched after the bar's nominal end but still
held an incomplete version of it (Yahoo publication delay). Asian 1h frames ended in a stub ~5 min old that stayed
frozen for the 1h cache TTL. Evidence: EU partial frames fetched median 247.8 min after bar start (p10 66.6, p90 255.6);
late share futures 13.9%, CFD 6.0%, Asian 2.5%, EM 2.7%; Asian 1h lag median 5.4 (p10 3.0).
Work dir: C:/Users/user/AppData/Local/Temp/claude/C--Users-user-OneDrive-Dokumente-13-Claude-ai-Personal-Tradebot/20ca5cfc-99be-4486-b6ab-7a3076fe9f95/scratchpad/recon/work/verify/S2_recon/di_latebars/
(copies of S2's s2_analyze.py / s2_replay.py; analyze copy only re-points input dir = S2 out, output dir = my out)

## Log
1. Code read (HEAD 39e8faf): `lag_min` (s2_replay.py:292) = logged ts of the run's FIRST row minus partial-bar START;
   `late` (s2_analyze.py:187) = pos <= k_at_start <=> end_eff[pos] <= first-row ts. The logged ts is the signals SAVE
   time at the END of scan_for_signals (scanner.py:830), while the batch fetch is the FIRST step of the scan
   (scanner.py:590-618). paper_trader_v4.py comments: "scan_for_signals ... takes 5-10 min" (l.1847), "scan takes ~10min"
   (l.1851), "scan takes 3-5 min" (l.1858). => the "fetch" time in S2 is really the save time; the true fetch is earlier
   by up to the scan duration. Main threat to test: late runs whose bar ended between the real fetch and the save.
   OHLCV disk cache TTL (ohlcv_cache.py:21-27): 1h=3600 s, 4h=14400 s, by file mtime (wall clock, not bar-aligned).
   save_state() (pre-scan, paper_trader_v4.py:1847) writes one snapshots row per portfolio => last CONSERVATIVE snapshot
   before a signals save ~= scan start (lower bound on fetch time).
2. Re-ran the cited script: copy of s2_analyze.py (only input dir -> S2 out, output dir -> di_latebars/out), cwd = di_latebars,
   `"C:/Users/user/anaconda3/envs/tradebot/python.exe" -I s2_analyze.py > out/analyze.txt` (18 s). Section E reproduces
   EXACTLY: EU late 0.839, FUT 0.139, CFD 0.060, ASIA 0.025, EM 0.027; EU lag p10/50/90 66.6/247.8/255.6 (n 4,305);
   ASIA 3.0/5.4/33.3 (n 557). Sections C-F byte-identical to S2's analyze.txt.
   Input integrity: S2 runs.parquet == the independent replay re-run (verify/S2_recon/out/runs.parquet) on
   symbol/run/run_start/run_type/pos/pos_bar/k_at_start/n_rows, lag diff 0; no duplicate (symbol, run_start); all UTC.
   EU bars on Yahoo are anchored at the session open: 4h starts 07:00/11:00/15:00 UTC (SAP.DE, AZN.L, MC.PA, NOKIA.HE),
   no DST change inside 04-28..05-27.
3. Fetch clock (v_scanclock.py -> out/v_scanclock.txt, out/scan_clock.parquet): every signals row of a scan carries ONE
   save timestamp (8,075 bursts, span 0 s); 3 CONSERVATIVE snapshots per cycle (7,726/8,075) = pre-scan l.1848,
   post-entry l.2062, finally l.2068. Pre-scan snapshot -> signals save = scan duration proxy: median 1.32 min,
   p90 2.43, p95 4.45, p99 5.86 (max 806 = restarts). The code comments' "5-10 min" are stale.
4. Alternative specs (v_late.py -> out/v_late.txt, out/partial_runs_eval.parquet), late = end_eff <= clock:
   | class | S2 (save ts) | scan-start clock | ambiguous (ended during scan) | +2 min | +5 min | +10 min | row-weighted S2 |
   | EU 4h | 0.839 | 0.819 | 0.021 | 0.791 | 0.400 | 0.097 | 0.872 |
   | FUT 4h | 0.139 | 0.129 | 0.010 | 0.129 | 0.091 | 0.071 | 0.230 |
   | CFD 4h | 0.060 | 0.046 | 0.013 | 0.043 | 0.043 | 0.036 | 0.038 |
   | ASIA 1h | 0.025 | 0.025 | 0 | 0.025 | 0.011 | 0.005 | 0.025 |
   | EM 1h | 0.027 | 0.020 | 0.007 | 0.020 | 0.014 | 0.014 | 0.026 |
   EU late share CI (bootstrap B=4000, seed 20261022): S2 0.839 [0.725, 0.925] by day (20 clusters), [0.733, 0.926] by
   refresh scan (44); scan-start clock 0.819 [0.697, 0.905] by day. Nominal end (start+4h) == end_eff for 99.9% of EU
   late bars (11:00 UTC 1,931, 15:00 UTC 1,675 of 3,613). EU denominator survivorship: only 56/7,351 EU runs unidentified
   or close/ER-mismatch. Late EU partial runs = 49.1% of ALL EU runs (47.9% scan-start clock).
   EU late runs (3,613): pos == k_at_start for 3,525 (the just-ended bar), 88 one bar older. Minutes from bar end to SCAN
   START: p5 1.9, p10 3.4, median 4.7, p90 10.0, p99 14.0 (logged ts: median 9.6). Frozen until next run: median 259 min
   (p10 244, ~= 4h TTL 14,400 s; p90 1,199 = overnight). |c_live/final close - 1| median 0.10% (p10 0.03%, p90 0.29%):
   nearly complete bars. 210 have er_weak flag.
   Yahoo-delay signature (EU runs whose last bar had just ended, by minutes bar end -> scan start):
   (0,2] late 119 / complete 15; (2,4] 973/106; (4,6] 1,072/78; (6,8] 584/52; (8,10] 360/26; (10,12] 220/34;
   (12,14] 169/82; (14,16] 24/106; >16 min: 0 late / 19 complete. Max late lag 14.3 min on .DE/.L/.PA/.MI/.MC/.SW/.AS
   => a ~15-min delayed EU feed, consistent with the claim's attribution (not shown by S2 itself).
   Mechanism that makes it SYSTEMATIC (not in the claim): disk-cache TTL 4h=14,400 s by file mtime + first fetch at the
   07:00 UTC open => refetches land 3-14 min after the 11:00/15:00 bar ends, inside the delay window, and the incomplete
   bar is then frozen ~4h.
5. Asian 1h (v_late.py + v_asia_types.py -> out/v_asia_types.txt): forming stubs (543 of 557 partial runs) start at
   minute 0; bar start -> logged ts median 5.4 (p10 3.0, p90 33.1), -> scan start median 3.8 (p10 1.6, p90 31.7); 78% <=
   10 min; frozen until next run median 61.6 min (p25 60.8, p75 62.7) => 1h TTL confirmed. BUT partial runs are only 31.7%
   of ASIA runs (33.3% of rows): complete 18.7% runs / 21.7% rows (open fetch at 00:0x UTC, frame ends on yesterday's
   final bar), unidentified 40.2% / 36.4% (same hourly refetch clock, start minute median 9.3, hours 2-5 UTC; last bar
   unknown), close/ER-mismatch 9.4% / 8.5%. "Asian 1h frames ended in a ~5-min stub" is shown for ~1/3 of Asian scan-time.

## Verdict: CONFIRMED (re-executed; numbers reproduce exactly; the main integrity threat moves EU 83.9% -> 81.9%)
- Strongest evidence (new, not in S2): crossover table in item 4. Late partials dominate 0-14 min after bar end, flip to
  complete at 14-16 min, zero late runs > 16 min. A revision/misidentification artifact would not depend on fetch time
  after bar end => ~15-min delayed EU data on Yahoo; live late bars were nearly complete (median |dclose| 0.10%).
- The +2/+5/+10 min columns measure how soon after bar end the refetch landed (median 4.7 min), NOT whether the bar was
  incomplete (that is the ER/close identification); they are not a fragility test.
- Corrections: (1) late EU frames were fetched a median 4.7 min (p10 3.4, p90 10.0, max ~14.3) after bar end at scan start,
  9.6 at the logged save; S2's "~7 min" is the median over ALL EU partial frames on the save clock. (2) Systematic
  because of the bot's 4h disk-cache TTL (14,400 s by mtime) phase-locked by the 07:00 UTC open fetch -> refetch at
  11:0x/15:0x inside the delay window, incomplete bar frozen ~4h (median 259 min); late partials = 49% of all EU runs.
  (3) Asian stub statement holds for identified partial runs only (31.7% runs / 33.3% rows); 22% of stubs > 10 min old
  (p90 33 min); 21.7% of Asian rows are complete open-fetch frames, 36.4% unidentified.
- Flags (not chased): unidentified Asian runs start 02-05 UTC mid-session (not the 00 UTC open), which contradicts S2's
  zero-volume-opening-bar guess; TSE lunch-break bar is a more plausible suspect (unverified). The 121 EU runs typed
  "complete" 0-4 min after bar end are probably partial bars whose close equalled the final close -> if so the EU late
  share is UNDERstated, not overstated.

## Commands (cwd = .../work/verify/S2_recon/di_latebars; python = "C:/Users/user/anaconda3/envs/tradebot/python.exe")
- `-I s2_analyze.py > out/analyze.txt` (copy; only input/output dirs changed; diff --strip-trailing-cr shows 3 hunks)
- `-I v_scanclock.py > out/v_scanclock.txt` (DB opened ?mode=ro; snapshots + DISTINCT signals.timestamp)
- `-B v_late.py > out/v_late.txt` (imports the byte-identical s2_replay.py copy for _load/_end_eff; no scoring, yfinance blocked)
- `-I v_asia_types.py > out/v_asia_types.txt`
No sampling: all 14,695 runs / 9,028 partial runs / 8,075 scan bursts used.
