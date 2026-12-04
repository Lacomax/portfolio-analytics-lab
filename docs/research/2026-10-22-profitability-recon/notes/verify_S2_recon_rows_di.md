# verify S2_recon — row-level agreement claim (data-integrity lens) — FINAL (verdict: WEAKENED)

Claim: across all logged signals, live score vs completed-bar score: Pearson 0.978, sign agreement 96.0%, |gap|>=15 on 7.6%;
live-eligible(45) not completed-eligible 7.1%; completed-eligible not live 8.9%; best EU 4h, worst FUT/ASIA 1h/EM 1h.
Work dir: C:/Users/user/AppData/Local/Temp/claude/C--Users-user-OneDrive-Dokumente-13-Claude-ai-Personal-Tradebot/20ca5cfc-99be-4486-b6ab-7a3076fe9f95/scratchpad/recon/work/verify/S2_recon/di_rows/
(copies of S2 scripts; s2_analyze.py output dir repointed to di_rows/out; inputs rows/runs/trades_comp.parquet copied from S2 out)

## Log
1. Re-ran S2's analysis on S2's rows.parquet (copy): `"C:/Users/user/anaconda3/envs/tradebot/python.exe" -I s2_analyze.py > out/analyze.txt`
   (cwd di_rows, output dir repointed) -> byte-IDENTICAL to S2's out/analyze.txt (diff empty). All claim numbers are in
   that file: Pearson 0.977731 [0.974,0.981], sign 0.960, |gap|>=15 0.0756 [0.065,0.087], live-not-comp45 0.0713
   [0.056,0.089], comp-not-live45 0.0888; EU 0.9943/2.06%/2.65%; FUT 0.9696/11.3%/10.1%; ASIA 0.9422/17.9%/11.7%;
   EM 0.954/18.4%/12.1%; CFD 0.914/2.3%/never eligible; sample 0.968 / 9.15% [7.9,10.7].
2. Input integrity (di_checks.py -> out/di_checks.txt): ids unique (761,564 export / 686,267 rows), 0 duplicate
   (symbol, ts) rows, all timestamps '+00:00' and ts_utc == parsed string, export == trading.db (read-only) on 5,000
   random ids for symbol/timestamp/score/quality/direction (exact), timeframe_reg constant per symbol and == universe
   (30 x 1h, 200 x 4h), quality labels only {EXCELLENT, GOOD, FAIR, POOR} on both sides and consistent with |score|
   buckets; missing 1h/4h rows = ROG.SW 1,347 only; runs sum to rows exactly. Unidentified frames spread (max TIT.MI 66%,
   AX 1h 44-60%), no symbol >= 90%.
3. Scan timing (scan_timing.py -> out/scan_timing.txt; only logs/paper_trader_v4.log is readable, 05-21..05-27, 468
   cycles; the rotated logs are OneDrive placeholders 'Permission denied'): signals.timestamp = save time after 'Scan
   complete', i.e. 77.5 s median (p10 69, p90 154 s) after the 4h batch-fetch start and 80 s median (p90 268 s) after the
   1h fetch start. Consecutive scan stamps 2.8 min median apart (di_checks). => the logged t is 1-4.5 min AFTER the data
   fetch; S_comp(t) can include a bar that ended between fetch and t (benchmark look-ahead). Tested in step 5.
4. Population selection (code read, scanner.py:592-601, 646-702, 738-746): equities are logged only while
   calendar.is_market_open; futures/CFDs are scanned 24/7 (incl. weekends, frozen frames). Logged rows exclude score==0,
   validate_signal rejects, STALE_GEOM drops (live tick beyond stop/target), unsizeable shares=0 -> the population is
   'signals that survived the live filters'; the completed-bar side is only evaluated where a live row exists.
5. Replay re-executed independently (di_replay_delta.py: imports the byte-identical copy of s2_replay.py, md5
   999f448e..., recomputes S_comp for every row; `"C:/Users/user/anaconda3/envs/tradebot/python.exe" -B di_replay_delta.py 3`,
   305 s, 3 workers, yfinance blocked) -> out/delta_rows.parquet. delta=0 reproduces S2's s_comp EXACTLY on all 686,267
   rows (max abs diff 0.0; k and q_comp identical) => replay deterministic, rows.parquet not corrupted.
   Look-ahead test (bar counts as completed only delta min after its effective end: fetch->save offset + Yahoo delay),
   di_delta_analyze.py -> out/di_delta.txt:
   | delta | rows changed | Pearson | sign | abs gap>=15 [day CI] | live-not-comp45 [day CI] | comp-not-live45 |
   | 0  | 0%   | 0.9777 | 96.0% | 7.56% [6.3,8.7] | 7.13% [5.7,8.7] | 8.88% |
   | 2  | 0.7% | 0.9779 | 96.0% | 7.48% | 7.09% | 8.84% |
   | 5  | 1.6% | 0.9779 | 96.0% | 7.47% | 7.12% | 8.82% |
   | 10 | 3.3% | 0.9769 | 95.9% | 7.68% [6.4,8.8] | 7.28% [5.8,9.0] | 8.92% |
   | 15 | 5.2% | 0.9755 | 95.8% | 8.02% [6.8,9.1] | 7.52% [6.0,9.1] | 9.10% |
   Per class at delta 10: EU 2.0%/2.7%, FUT 11.4%/10.2%, ASIA 19.6%/12.9%, EM 18.4%/13.0%. => no look-ahead artifact.
6. Weighting / frozen rows (di_weighting.py -> out/di_weighting.txt; my metric code first reproduces S2 section A exactly).
   Market-active = a final Yahoo 1h bar of the symbol covers t. 28.7% of rows are logged while the market is closed:
   CFD 79.5%, FUT 36.3% (20.5% weekend NY clock), EU 2.5%, ASIA 5.8%, EM 0%.
   Active rows only (489,215): Pearson 0.979, sign 95.6%, gap>=15 8.6% [7.5,9.7], live-not-comp 6.6% [5.3,8.0],
   comp-not-live 9.0% [7.4,10.8] -> pooled headline robust (+1.0 pp on gap>=15).
   Per class, active only: EU 0.994 / 1.96% / 2.6%; FUT 0.968 / 13.5% [11.0,16.0] / 10.7% (comp-not-live 16.1%);
   ASIA 0.939 / 19.0% / 12.1%; EM unchanged; CFD 0.708 / 9.9% [7.2,12.5] (vs 0.914 / 2.3% all rows) => S2's CFD line
   is mostly closed-market frozen frames (inactive CFD rows: gap>=15 0.3%).
   State-weighted (one obs per unique symbol x live run x completed window: 25,287 states for 686,267 rows):
   Pearson 0.963, gap>=15 15.1% [14.0,16.3], live-not-comp 9.8% [8.6,10.9], comp-not-live 12.7%; EU 14.2% / 8.6%,
   ASIA 15.5% / 9.6%, FUT 16.9% / 11.4%, EM 20.0% / 15.1% => the ranking (EU best) survives, but EU's 7-10x advantage
   in row terms is mostly time-weighting by long-lived complete frames (state view: EU 8.6% vs FUT 11.4% flips).
7. Survivorship (di_coverage.py -> out/di_coverage.txt): share of market-active scan slots with a logged row:
   FUT 99.4%, CFD 99.5%, EU 93.1%, ASIA 54.6% (all 17 TSE symbols 28-34%, uniform), EM 57.4%. Uniform per-symbol
   coverage points to batch/calendar-level gaps, not data-dependent drops (not verified; scanner also drops
   score==0 / STALE_GEOM / unsizeable / validation rows before logging). comp-not-live is therefore conditional on a
   live row existing. Bot outages: 05-09 09:02 -> 05-11 04:59 (44 h), 05-22 20:32 -> 05-24 09:51, 05-16 11:31 -> 05-17 19:51.
8. ASIA/EM by hour (di_hours.py -> out/di_hours.txt): gap>=15 concentrates at 01:00-02:00 UTC (ASX 56%, TSE 54%) vs
   0-25% other hours: the first in-session stub fetch (consistent with S2 section D), not a clock misalignment (hour 0
   rows: 0.0-0.7%).
9. TSE coverage (di_tse_days.py -> out/di_tse_days.txt): 18 TSE symbols logged daily through 2026-05-13, only 4 from
   2026-05-14 on (none 05-04/05-05, Japanese holidays). The low TSE coverage is a mid-window date cutoff (14 symbols stop
   being logged), not frame-dependent dropping. Cause not checked (shares=0 board-lot guard is a candidate).
10. Scan timing (scan_timing.py): use median/p90 only (the 48,403 s max spans an outage).

## Verdict: WEAKENED
Reproduced exactly: analysis output byte-identical; independent replay matches S2's s_comp/k/q on all 686,267 rows;
inputs clean (unique ids, no duplicate rows, UTC everywhere, export == DB, constant timeframe labels, clean quality
labels). Pooled headline robust to look-ahead (delta 0-15 min: gap>=15 7.5-8.0%, flips 7.1-7.5%) and to dropping
closed-market rows (8.6% / 6.6% / 9.0%). Overstated parts:
- Scope: '1h/4h logged signals' (686,267 of 761,564 rows = 90%); 5m US + EM-ADR rows (73,950) and ROG.SW are not covered.
- CFD 2.3% is a closed-market frozen-frame artifact (79.5% of CFD rows inactive; active CFD Pearson 0.708, gap>=15
  9.9%); CFD has the lowest Pearson in every spec. No decision impact (CFD never eligible).
- FUT pooled numbers are diluted by frozen weekend/closed rows (36%): active FUT gap>=15 13.5%, comp-not-live 16.1%.
- Class spread depends on weighting: per distinct state, gap>=15 15.1%, flips 9.8%; EU 8.6% vs FUT 11.4% flips
  (ranking EU < ASIA < FUT < EM holds, the 7-10x EU advantage does not).
- comp-not-live 8.9% is conditional on a logged live row (ASIA logs 54.6% of active slots, TSE cut to 4 symbols from
  05-14; EM 57.4%).
- 20K stratified-sample figures are unweighted (strata weights computed but not applied): design-dependent, not
  population estimates; they add no corroboration beyond the full-population numbers.

## Reproduce (cwd = .../work/verify/S2_recon/di_rows, tradebot python, READ-ONLY)
- -I s2_analyze.py > out/analyze.txt  (diff vs S2 out/analyze.txt: identical)
- -B di_replay_delta.py 3   (305 s) ; -I di_delta_analyze.py > out/di_delta.txt
- -I di_checks.py > out/di_checks.txt ; -I di_weighting.py > out/di_weighting.txt ; -I di_coverage.py > out/di_coverage.txt
- -I scan_timing.py > out/scan_timing.txt ; -I di_hours.py > out/di_hours.txt ; -I di_tse_days.py > out/di_tse_days.txt
No sampling except S2's own 20K sample (re-run unchanged) and a 5,000-id random DB spot check (seed 2026).
