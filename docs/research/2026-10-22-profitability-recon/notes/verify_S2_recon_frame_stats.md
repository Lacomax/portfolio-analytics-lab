# verify S2_recon — frame identification + incomplete-bar time shares (statistics lens) — FINAL

Claim: live frame identified exactly (c_live backed out of stop/target/rr == components.signal_price to 2e-16, tested
against logged 10-bar ER); live scored a frame whose last bar was incomplete for EU 42%, FUT 70%, ASIA 1h 34%,
EM 87%, CFD 19% of scan-time. Evidence: 14,695 runs; complete_current 38.3%, partial_forming 18.5%,
partial_completed_since 34.2%, stale 1.5%, unidentified 5.5% (36% of ASIA). Forming rows: S_drop == S_comp (4e-6),
mean |gap| 9.2, 18.3% >= 15. Completed-since rows: |S_live - S_fin| 5.3 vs |S_fin - S_comp| 0.35.

Work dir: C:/Users/user/AppData/Local/Temp/claude/C--Users-user-OneDrive-Dokumente-13-Claude-ai-Personal-Tradebot/20ca5cfc-99be-4486-b6ab-7a3076fe9f95/scratchpad/recon/work/verify/S2_recon/stats_frame/
(s2_replay.py byte-identical copy; s2_analyze.py / s2_extra.py: only the output dir line changed; CRLF->LF by sed)

## Log
1. Started: "C:/Users/user/anaconda3/envs/tradebot/python.exe" -B s2_replay.py 4  (cwd = stats_frame) -> out/
2. Replay re-run done (240 s): symbols=231 rows=686,267 runs=14,695 trades=551, memo 17,095. v2_compare.py: runs.parquet,
   rows.parquet, trades_comp.parquet value-identical to S2's originals (q_* differ only None vs NaN repr; v2b_q.py: 0).
   s2_analyze.py on the rerun: section C (frame shares, per-type gaps, decomposition) IDENTICAL to S2's analyze.txt;
   only section B (stratified sample; row order from imap_unordered changes the draw) differs, immaterially.
3. v0_inputs.py (all 687,614 1h/4h signals rows): c_live = (target + rr*stop)/(1+rr) vs components.signal_price:
   max rel diff 3.3e-16 (1-1.5 ulp) on the 96.3% of rows that log signal_price; 25,243 rows (3.7%) have NO
   signal_price, so the back-out is unchecked there. CONFIRMED.
   BUT the logged ER is degenerate on 7.4% of rows (ER == 0.05 floor: 50,592 rows; FUT 22,170, EU 17,819, CFD 8,568,
   ASIA 1,874, EM 161), + ER == 0.5 (flat/insufficient) 1,525, ER == 1.0 (clip) 2,228. efficiency_ratio() floors at
   0.05 (src/indicators/core.py:514) -> on those rows "ER match at 1e-7" only means raw ER <= 0.05: weak test.
   S2 computed an er_weak flag but never used it in the classification.
4. Code fact: equity-like symbols are scanned only while their market is open (scanner.py:599-602); futures and CFDs
   are scanned 24/7 (rows every 5 min incl. weekends). OHLCV disk cache TTL 1h=3600 s, 4h=14400 s
   (src/market_data/ohlcv_cache.py:21-27): one fetch per TTL, frame frozen in between -> rows are heavily
   autocorrelated (runs). Started v1_ident.py (3 workers): re-runs ONLY the identification, enumerating all hypotheses.
5. v1_ident.py (77 s, 3 workers) -> out/ident_runs.parquet: replica of S2's identification reproduces run_type and pos
   for 14,695/14,695 runs (0 mismatches); additionally enumerates every hypothesis.
6. v3_shares.py -> out/v3_shares.txt (day/symbol cluster bootstrap B=2000, seed 20261022):
   S2 shares reproduce: EU 42.4 [day CI 40.0, 44.8] (k=20 days), FUT 69.9 [62.3, 76.4] (28), ASIA 34.0 [29.0, 37.9] (19),
   EM 87.4 [83.3, 91.2] (19), CFD 18.7 [14.1, 22.7] (28). Bounds with unknown rows: EU [42.4, 43.2], FUT [69.9, 78.0],
   ASIA [34.0, 79.0], EM [87.4, 88.5], CFD [18.7, 22.5].
   Weighting sensitivity: in-session rows only (t inside a final bar [start, end_eff)): EU 42.7, FUT 81.2 [75.8, 85.8],
   ASIA 36.1, EM 87.4, CFD 67.7 [65.1, 70.4]  (CFD rows are 80.8% out-of-session, FUT 31.7%). Run-weighted: EU 58.8,
   FUT 79.3, ASIA 32.5, EM 85.4, CFD 43.6. Live-eligible rows only: EU 44.0, FUT 69.7, ASIA 33.4, EM 82.2 (CFD none).
   Decomposition is largely by construction: partial_forming rows: 99.75% evaluate the SAME memo key (ws, k) for S_drop and
   S_comp (identity, not evidence); partial_completed_since: 88.7% have S_fin == S_comp by construction (pos == k, same
   window), mean 0.0000; the other 11.3% average 3.14 -> the 0.35 is a diluted mean. Real evidence = noise-floor
   contrast: complete_current mean|gap| 0.23 [0.19, 0.29], >=15 0.1% vs partial_forming 9.16 [8.31, 10.04], 18.3%
   [15.6, 21.0]; run-weighted 0.33 vs 10.20 (robust).
7. v4_ident_analyze.py / v5_ambig.py -> out/v4_ident.txt, out/v5_ambig.txt:
   Multiple testing: far offsets [-60,-20] (implausible frames) as an empirical null: complete hypotheses 0/546,161
   false matches (regular ER); partial hypotheses 1.85e-4 per test (regular ER) vs 5.7e-2 per test when the logged ER is
   degenerate (0.05 floor / 0.5). Expected chance identifications in S2's search ranges: ~13 of 13,565 regular-ER runs
   (negligible) but ~326 of 1,130 ER-degenerate runs.
   Genuine ambiguity (distinct matching positions, after merging partial(e) == complete(e)): 1,327/13,337 identified runs
   (9.9%; 4.8% for regular ER, 63-71% for ER 0.05/0.5/1.0); 463 runs (3.5%) have candidates that disagree on
   incomplete-vs-complete. Alternative tie-breaks (latest / earliest position first) move shares: EU 42.4 -> 46.9/45.4,
   CFD 18.7 -> 23.7/24.7, FUT 69.9 -> 70.8/70.4, ASIA 34.0 -> 34.9/35.1, EM 87.4 -> 87.7/88.2.
   ER-degenerate runs -> unknown: EU 39.4, FUT 64.4, ASIA 30.5, EM 79.7, CFD 16.8 (lower bounds).
   Tolerances: ER 1e-9/1e-12/1e-5 and close 1e-9: shares unchanged to 0.1 pp.
8. v5_ambig.py + v6_lagrows.py + v7_examples.py: partial frames fetched AFTER the bar ended: EU median 9.6 min after
   end (96.8% <= 20 min: consistent with the delayed feed). FUT: 40.5% of such runs fetched > 60 min after end ->
   33,214 rows = 9.6% of FUT rows, 13.8% of FUT 'incomplete' rows, and 77% of FUT weekend incomplete rows. Examples
   (CT/KC/CC/HE-FUT): the final Yahoo bar's close is a settlement-type print appended later (e.g. HE-FUT 2026-05-12 16:00
   bucket: live 98.45 fetched 3.4 h after the bucket ended; final 1h bar 18:00 jumps 98.375 -> 102.925); weekend fetches
   2 days later still lacked it. => revision of a finished bar, not a forming bar. Treating them as revisions: FUT 69.9 ->
   60.3 (all rows), 81.2 -> 79.9 (in-session).
9. v8_unident.py / v9_asia.py: unknown runs re-tested with alternative cleaning. Keeping zero-volume bars (live window
   evidently kept them) identifies 486 of 870 previously-unknown Asian runs as partial (11 ER-degenerate, excluded) and
   386 rows as complete. Asia 1h incomplete share: 34.0% [29.2, 37.9] -> 56.9% [50.1, 62.0] (day CI), bound
   [56.9, 77.8], 72.0% among identified rows; in-session 36.1 -> 60.5. No alternative spec helps FUT/CFD/EU unknowns.

## Conclusion — verdict WEAKENED (re-run: yes)
- Reproduced: replay value-identical (rows/runs/trades_comp), analyze.txt section C byte-identical; 14,695 runs;
  per-class scan-time shares EU 42.4, FUT 69.9, ASIA 34.0, EM 87.4, CFD 18.7 exactly as claimed. Back-out exact
  (<= 3.3e-16) on the 96.3% of rows that log signal_price.
- "Identified exactly" is overstated: logged ER is degenerate (0.05 floor / 0.5 / 1.0) on ~7.9% of rows, where a
  partial hypothesis false-matches 5.7% per test; 9.9% of identified runs match > 1 distinct frame (4.8% regular ER);
  tie-break choice moves EU 42.4 -> 46.9 and CFD 18.7 -> 24.7. For regular-ER runs the method is sound (0 false complete
  matches in 546K null tests; ~13 expected chance IDs in 13.6K runs). Tolerance changes: no effect.
- Asia 1h 34% is a lower bound, not a point estimate: unknown rows are 45% (36.4 unidentified + 8.5 close-match/ER-
  mismatch). Keeping zero-volume bars (one of 3 alternative cleanings tried; raw ~ same; drop-zero no help) identifies
  most of them as partial: 56.9% [50.1, 62.0], bound [56.9, 77.8], 72% among identified. New matches sit at offsets
  -1..+1 only (98/110/278), none at -3/-2 -> not chance. This confirms S2's own unverified zero-volume caveat.
- Scan-time weighting hides large in-session differences (claim is literally correct "of scan-time"; sensitivity, not
  error): CFD 67.7% [65.1, 70.4] in-session (81% of CFD rows are out-of-session frozen frames), FUT 81.2% [75.8, 85.8].
- FUT includes ~10 pp (33K rows, mostly weekends) of frames fetched > 60 min after the bar ended whose close later
  changed to a settlement-type print Yahoo published hours/days later: a revision a bar-close rule would not avoid.
  FUT 69.9 -> 60.3 if those are excluded (in-session 81.2 -> 79.9).
- Decomposition evidence is mostly tautological (S_drop == S_comp is the same memo key on 99.75% of forming rows;
  |S_fin - S_comp| = 0.35 is 88.7% structural zeros + 3.14 on the rest). The valid evidence for "the gap is the
  forming bar" is the noise-floor contrast: complete_current mean|gap| 0.23 [0.19, 0.29] vs partial_forming 9.16
  [8.31, 10.04] (>= 15: 0.1% vs 18.3% [15.6, 21.0]); robust run-weighted (0.33 vs 10.20).
- CI method: day-cluster percentile bootstrap (B=2000), 19-28 clusters per class (effective N = days; EU is one clock);
  may under-cover slightly; EM symbol-cluster CI (k=3) not meaningful. 5 classes -> mild multiplicity, no change.
- git status --porcelain: empty.
