# verify F3_signals — filters/placebo claim, data-integrity lens

Verifier: verify/F3_signals/di_filters. Started 2026-10-22 22:48 local. Status: IN PROGRESS.
Work dir: `recon/work/verify/F3_signals/di_filters/` (copies of f3_filters.py, f3_common.py, f3_skip_hourly.py, f3_panel.py; originals untouched).

Claim under test (F3_signals TL;DR 4): entry filters did not create an edge; 79% of classified gate-passing SKIP portfolio-hours were
portfolio-state rationing; that placebo is indistinguishable from ENTERED; Sector SHORT block's raw value is beta, not selection.

## Runs
- (pending) unchanged f3_filters.py on original parquets -> f3_filters_rerun_origparquet.log
- (pending) f3_skip_hourly.py + f3_panel.py regenerated in this folder, then f3_filters on regenerated parquets

### R1 — reproduction (DONE, 22:50)
- Unchanged `f3_filters.py` run from di_filters/ on the ORIGINAL parquets (`PYTHONIOENCODING=utf-8 python -B f3_filters.py > f3_filters_rerun_origparquet.log`, 19 s):
  log and filters_by_group_side/by_group/by_category CSVs are byte-identical to F3's; filters_portfolio_hours.parquet md5 identical (a6d19604...).
- End-to-end regeneration in di_filters/: `f3_skip_hourly.py` (SQL GROUP BY on ?mode=ro DB: 502,238 rows, sum n 3,647,641 = DB SKIP total) and
  `f3_panel.py` (66,315 rows, 340 symbols) -> parquets md5-identical to F3's (skip a02f97e9..., panel 2f474d87...).
  `local_run/f3_filters_local.py` (only change: read the regenerated local parquets) -> log byte-identical. Every number in the claim is reproduced.
- Claim numbers vs log: all match, EXCEPT a label slip: "-1.47% at 3d" is the b_market_gate SHORT row (section F); the "Sector: SHORT blocked" row itself is -1.38% at 3d (section B). 1d: -0.563 (sector row) vs -0.57 (gate-short row).

### R2 — integrity checks + alternative specs (DONE 23:05; `di_skip_last.py` -> di_skip_last.log, `di_alt.py` -> di_alt.log, di_alt_specs.csv)
Integrity (all PASS): every ts in decisions/positions/trades/signals ends +00:00 (SQL NOT LIKE = 0), 'T' separator everywhere, so substr(ts,1,13) is a UTC hour;
portfolio labels identical in all tables; panel unique on (symbol,hr); L = exactly 5 x panel rows (no merge explosion); entry_quality labels clean;
portfolio_flags always 5 chars and position i only ever shows its own lowercase letter (c,h,s,k,m) -> holding detection correct;
recomputed s_1d/sx_1d identical to F3's; ENTRY decisions (persisted from 05-06) match ENTERED hours 99.8% (1 miss = LC, not in panel); 93% of ENTERED hours after 05-06 have an ENTRY decision the same hour.
Units of the 79%: 78.9% of portfolio-hours (71,364/90,409); 68.7% of unique (symbol, entry bar) signals (16,481/23,982); 82.2% in market-open hours; 78.2% if the reason in force at the END of the hour is used (4,814 portfolio-hours change group).
MASKING (first failing check only): of portfolio-state portfolio-hours, 18.8% were market-closed hours (would otherwise be 'Market closed'); of the 21,482 equity-short ones, 96.1% had the scanner's own sector flag False (would otherwise be 'Sector: SHORT blocked'; flag validated: False on 97.5% of actual 'Sector: SHORT blocked' rows).
no_decision: 6,239 gate-passing portfolio-hours; 99.2% are hours in which that portfolio logged NO SKIP at all (portfolio not evaluating); CARVER 3,079, MAX 2,091; 05-12 alone 1,806. Censoring, not a join failure.
Placebo vs ENTERED, JOINT day-block bootstrap of the difference (L=k+1), 1d group-excess:
- longs: baseline -0.03 [-0.51,+0.39] (width 0.91 pp); strict symbol-agnostic placebo -0.03; clean placebo (equities, sector OK, market open) -0.11 [-0.51,+0.26]; bucket-matched 0.00 [-0.43,+0.41]; e_dir sign -0.04; deduped excess base -0.04; per-portfolio rows -0.03; end-of-hour reason -0.03; market-open -0.01. ENTERED never better than placebo. 3d: -0.60..-0.83, CIs incl 0.
- shorts (ENTERED n=37, 14 days): baseline -0.67 [-1.63,+0.01]; strict -0.67 [-1.63,-0.01]; deduped base -0.70 [-1.67,-0.00]; market-open -0.72 [-1.68,-0.02]; bucket-matched -0.47 [-1.15,+0.07]. ENTERED shorts were WORSE than placebo, borderline significant -> "cannot be told apart" is fragile on the short side (adverse direction).
Sector gate: F3's comparator (shorts skipped on capacity) is ~96% would-be-sector-blocked for equities -> blocked-vs-blocked, cannot test selection.
Outcome-independent test (all gate-passing EQUITY signals, one per symbol x entry bar, scanner sector flag False vs True):
- shorts: flag False n=5,952 vs True n=219 (13 d): excess 1d -0.164 vs +0.114, diff -0.28 [-1.01,+0.63] p=0.52 -> inconclusive (power); raw -0.600 vs -0.116; beta part (raw-excess) -0.436 vs -0.229.
- longs: flag False n=497 vs True 5,974: excess 1d -0.287 vs -0.031, diff -0.26 [-0.53,-0.03] p=0.025 (3d -0.41 [-0.91,+0.02]) -> the sector flag DID pick relatively worse longs (exploratory, 1 of many tests).

### R3 — masking quantified (`di_mask.py` -> di_mask.log)
- Of 71,364 portfolio-state portfolio-hours, 46.3% would have been blocked anyway by a later gate the data can identify (market closed at signal time 18.8%, OR equity with scanner sector flag False 31.2%); unique signals 43.0%; longs 25.8%, shorts 70.9%.
- Portfolio-state AND no identifiable later block = 38,295 of 90,409 classified gate-passing SKIP portfolio-hours = 42.4% (upper bound for "pure capacity rationing": commission/R:R/choppy masking is not identifiable).
- Per portfolio the portfolio-state share is 75-85% (CARVER 85%).
- ENTERED vs ENTRY decisions: 399/429 same hour, 15 at +3h or more, 4 at -3h or more, 11 none -> not material.

## Verdict: WEAKENED (reran = true)
Numbers and joins reproduce exactly and the bottom line (no filter-created edge; ENTERED never better than placebo in 10 specs) survives.
Overstated parts: (1) "79% rationing" = 79% of portfolio-hours by FIRST failing check; 69% of unique signals; ~46% of those would have been blocked anyway
(market closed / sector) -> strict capacity rationing <= 42% of classified skips. (2) "cannot be told apart": true for longs but low power (diff CI width ~0.9 pp at 1d);
for shorts ENTERED was worse by -0.67 pp [-1.63,+0.01], CI excludes 0 in 3 of 10 specs. (3) Sector SHORT "beta, not selection": raw-vs-excess supports "mostly beta",
but F3's comparator (capacity-skipped shorts) is 96% would-be-sector-blocked, so selection was not tested; the clean flag test is inconclusive (-0.28 pp [-1.01,+0.63], n=219 sector-OK shorts);
on longs the sector flag shows relative selection (-0.26 pp [-0.53,-0.03], exploratory). (4) "-1.47% at 3d" is the market-gate-short row; Sector-SHORT row is -1.38%.

### R4 — like-for-like share + flag specificity (`di_flagspec.py` -> di_flagspec.log)
- Market-open hours only (denominator 70,540 classified gate-passing SKIP portfolio-hours): portfolio-state 82.2%; portfolio-state AND no sector block (flag not False) 54.3%
  (unique signals 45.5%); longs 82.6% vs shorts 26.5%. This replaces the 42% above (that one mixed units: closed-hour rows removed from numerator only).
- Sector-flag specificity on equity rows that provably PASSED the sector/calendar check (entry_pipeline.py:539-690 order): ENTERED longs 0.4% False (n=480),
  ENTERED shorts 13.2% (n=38); end-of-hour quality-check reason longs 0.1% (n=8,400), shorts 4.8% (n=392); ENTER_FAILED 0% (n=750).
  Base rate among gate-passing equity rows: longs 7.7%, shorts 96.4%. Sensitivity on gate-passing 'Sector: SHORT blocked' rows 97.5%.
  -> flag is a reliable proxy; masking figures stand (short-side leakage ~5-13%).
- Raw vs excess: "ENTERED never better than placebo" holds in group-EXCESS only; in RAW terms ENTERED longs were above placebo in every spec (baseline +0.19 pp [-0.29,+0.61], n.s.; beta/timing).
- T2 long-side sector result (p=0.025) is one of ~10 T2 tests -> would not survive BH; exploratory only.
- Repo: `git status --porcelain` -> empty (clean) at ~23:15.
Final verdict: WEAKENED.
