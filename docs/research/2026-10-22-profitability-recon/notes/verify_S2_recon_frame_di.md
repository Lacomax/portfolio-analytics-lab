# verify_S2_recon_frame_di — adversarial data-integrity check of the S2 frame-identification claim

Status: FINAL (verdict WEAKENED)
Claim: live frame identified exactly (c_live = (target + rr*stop)/(1+rr) == components.signal_price to 2e-16; hypotheses tested
against logged 10-bar ER). Incomplete last bar share of scan-time: EU 42%, FUT 70%, ASIA 1h 34%, EM 87%, CFD 19%.
Row shares: complete_current 38.3%, partial_forming 18.5%, partial_completed_since 34.2%, complete_stale 1.5%, unidentified 5.5%.
partial_forming: S_drop == S_comp (4e-6), mean |gap| 9.2, 18.3% >= 15; partial_completed_since: |S_live-S_fin| 5.3 vs |S_fin-S_comp| 0.35.
Work dir: C:/Users/user/AppData/Local/Temp/claude/C--Users-user-OneDrive-Dokumente-13-Claude-ai-Personal-Tradebot/20ca5cfc-99be-4486-b6ab-7a3076fe9f95/scratchpad/recon/work/verify/S2_recon/di_frame/
(copies of s2_replay.py [byte-identical], s2_analyze.py [only O output path changed], s2_extra.py)

## Log
1. Code re-read (HEAD): scanner.py:649-659 ER = efficiency_ratio_from_df(df,10) on the same batch df the scorer saw; ER is floored
   at 0.05 and returns 0.5 when flat / <11 bars (src/indicators/core.py:474-517) -> logged ER 0.05/0.5 are degenerate keys.
   Rows are logged only for signals that survive score != 0, validate_signal, STALE_GEOM (live tick beyond stop/target) and
   UNSIZEABLE drops (scanner.py:651-754, saved at :830) -> "row share" = share of LOGGED scans, not of all scan-time.
2. Replay re-run started: "C:/Users/user/anaconda3/envs/tradebot/python.exe" -B s2_replay.py 4 (cwd = di_frame).
3. Replay re-run done (249 s): rows=686267 runs=14695 trades=551 memo 17095 -- same counts as S2. s2_analyze.py on my outputs:
   section C (frame shares, per-type gaps, S_drop vs S_comp 4e-6, |S_live-S_fin| 5.32 / |S_fin-S_comp| 0.354) is BYTE-IDENTICAL to S2's
   analyze.txt. (Section B stratified sample differs slightly: row order from imap_unordered changes the draw; not this claim.)
4. v0_basic.py: c_live vs components.signal_price on all 661,130 rows that carry it (25,137 NaN): max rel diff 3.3e-16 -> CONFIRMED.
   signals: 0 duplicate ids, 0 duplicate (symbol, ts). Inter-row gap per symbol median 224.6 s (not 300 s), p95 761 s, p99 3289 s.
   ER at run start: 1,109 runs ER == 0.05 (floor) + 21 == 0.5 -> 1,130 er_weak runs (7.7%), 52,304 rows.
5. v1_weights.py (out/v1_weights_S2orig.txt): incomplete share under alternative weightings
   (a) S2 row-weighted: EU 42.4 FUT 69.9 ASIA 34.0 EM 87.4 CFD 18.7 (reproduced)
   (b) time-weighted (dt to next row, cap 15 min): EU 48.5 FUT 73.0 ASIA 32.6 EM 85.0 CFD 23.5
   (c) FUT/CFD only while CME open: FUT 74.6, CFD 23.8 (weekend rows are 43% complete_current -> they DEFLATE, not inflate, FUT)
   (c+b) EU 48.5 FUT 77.2 ASIA 32.6 EM 85.0 CFD 28.0
   (d) er_weak runs excluded: EU 42.8 FUT 69.2 ASIA 32.4 EM 86.9 CFD 18.8 (robust)
   Unidentified + close-mismatch rows: ASIA 45.0%, FUT 8.1% -> upper bound incomplete ASIA 79%, FUT 78%.
6. v4_atr.py: close+ER identify closes only. ATR identity (c_atr vs Wilder ATR on final bars<=pos, rel<1e-4) on complete_current:
   EU 94.6%, CFD 89.0%, ASIA 89.2%, EM 42.1%, FUT 42.2% (31.6% of FUT complete_current rows differ >=1e-3, 12.9% >=1e-2).
   complete_ahead (counted as incomplete) mismatches ATR in 82-99% -> consistent with genuinely forming bars.
7. v3_ident.py (out/v3_runs.parquet, 55 s) re-identifies every run under alternative specs; v5_specs.py (out/v5_specs.txt):
   orig rule reproduces S2 on 14,695/14,695 runs and 686,267/686,267 row frames. Tight (1e-9/1e-10) and loose (1e-4/1e-5)
   tolerances change shares by <= 0.4 pp. Raw (uncleaned) closes are worse for EU (unidentified 0.7 -> 4.7%).
   TOGGLE (re-insert one bar removed by the cleaning replica, or drop one): identifies 857/870 Asian unidentified runs
   (778 partial, 79 complete; 842 via 'add', i.e. the zero-volume opening bar that live still had) -> ASIA incomplete 34.0% -> 74.1%
   (unidentified 45.0% -> 0.6%). FUT 69.9 -> 70.3. Others unchanged.
8. v10_placebo.py + v11 (out/v11_placebo_eval.txt): logged ER replaced by another frame's ER (same symbol, 7 runs later).
   False-positive match rate of S2's rule: 0.6-1.4% of runs (0-0.12% when the placebo ER is not the 0.05 floor) vs real
   identification 91-99% (ASIA 50%). Toggle search FP 1.2-2.0% (0-0.6% non-degenerate) vs 98.5% success on real Asian
   unidentified runs. => the identification is highly specific; the Asian re-identification is credible.
9. v6_amb_lag.py (out/v6_amb_lag.txt): after collapsing trivial pairs (partial(p) with c_live == final close == complete(p)),
   526 runs / 28,234 rows (4.1%) have matches that disagree on complete-vs-incomplete (64% with ER at the 0.05 floor); S2's
   'complete first' order resolves them toward complete. 1,056 runs / 38,953 rows ambiguous in position only; 23,915 rows
   (v7) straddle forming vs completed-since -> the 18.5 / 34.2 split carries ~3.5 pp position uncertainty.
   Fetch lag after the identified partial bar's effective end: EU late partials are 0-20 min after end (36.7% of EU rows;
   consistent with Yahoo's ~15-min EU delay; median close gap 9.5e-4). FUT: 9.98% of FUT rows (34,464) are partial frames
   fetched > 30 min after the bar end, concentrated Fri 18h / Sat / Sun 00h NY.
10. v8_friday.py: those weekend FUT frames hold the Friday last bar with a close that differs from today's final 4h AND final 1h
   closes (final 4h == final 1h in 105/105 runs; live == final in 0/105), fetched 100+ min after the 17:00 ET close and replaced
   by Yahoo ~19 h later (ES-FUT 05-01: live 7247.75 until Sat 12:08 NY, then 7258.00 == final). From the scorer's side this is
   still a NON-FINAL last bar, so S2's label is defensible; late ingestion vs settlement-type overwrite cannot be told apart
   with one 1h bar in the bucket. CAVEAT only: ~10 pp of FUT rows are a non-final Friday bar held over the weekend, and S2's
   'settled-bar revisions immaterial' test only covered complete frames. v9_snapdiff.py: in the bot's own 05-27 cached frames,
   FUT last-bar-of-day closes differ from today's in 3.6% of bars vs 0.04% for other bars (EU 0.0% / 0.05%).
   Defensible FUT alternatives all stay >= 70%: CME-open-hours only 74.6%, time-weighted 71-73%, both 77.2%.
   (Excluding the weekend frames entirely would give 59.9%, but that drops non-final bars the scorer did see -> not used.)
   Note S2's hint that frozen weekend rows inflate the pooled 53% runs the other way: excluding FUT/CFD closed hours gives 54.6%.
11. v7_time.py (out/v7_time.txt): row spacing is uneven (EU mean gap 4.4 min 10-14h Berlin, 6.7 / 11.2 / 11.7 min at 15/16/17h,
   when ~90% of EU frames are incomplete). Time-weighted incomplete share by cap 5/10/15/30 min: EU 43.3/46.8/48.5/49.9,
   CFD 21.5/23.1/23.5/23.5, FUT 71.3/72.7/73.0/72.8, ASIA 33.5/33.0/32.6/31.5, EM 87.4/86.4/85.0/84.6.
   => S2's 'scan-time' numbers are scan-COUNT (row) shares.
12. S_drop == S_comp (4e-6) holds by construction: k == pos-1 on 100% of partial_forming rows (same end bar; only window start
   differs). Independent support is the complete_current noise floor: mean |S_live - S_comp| EU 0.22, CFD 0.01, ASIA 0.22,
   EM 0.24, FUT 0.46. Per-kind gaps: EU late-0-30m partial |S_live-S_fin| 2.9 vs forming 10.0; FUT weekend-revision frames 7.8.

## Verdict: WEAKENED
Mechanics confirmed (c_live == signal_price to 3.3e-16 on 661,130 rows; rule reproduced exactly; tolerance-robust; placebo FP
<= 1.4%). The per-class percentages reproduce only under S2's exact spec and are fragile/understated:
- "Identified exactly" fails for ASIA: 45% of Asian rows unmatched under S2's rule; one-bar toggle (re-insert the cleaning-removed
  zero-volume opening bar) identifies 857/870 runs (placebo FP <= 2%) -> ASIA ~74% incomplete; 34% is a lower bound.
- 'Scan-time' = share of LOGGED scans (rows). Time-weighted: EU 47-50%, CFD 22-23%. Rows exist only for signals surviving
  score != 0 / validation / STALE_GEOM / UNSIZEABLE; whether those drops correlate with frame type was NOT measured.
- S_drop == S_comp (4e-6) is true by construction (k == pos-1 on 100% of partial_forming rows): not independent evidence;
  the support is the complete_current noise floor 0.01-0.46.
- Identification slack: 4.1% rows status-ambiguous (64% at the ER 0.05 floor), resolved toward 'complete' by the search order;
  ~3.5% rows ambiguous between forming and completed-since; close+ER do not check H/L/V (FUT complete_current ATR match only
  42%) -> FUT/others are, if anything, lower bounds.
Corrected: incomplete last bar on logged scans EU 42% (47-50% time-weighted), FUT 70-77%, ASIA 34-74% (~74% best estimate),
EM 85-87%, CFD 19-28%. Directionally right; several class figures understated, none overstated.
Open caveats (not analysed): ATR mismatch vs fetch lag on FUT complete frames; survivorship of dropped scans by frame type.
Final git status --porcelain on the repo: empty.
