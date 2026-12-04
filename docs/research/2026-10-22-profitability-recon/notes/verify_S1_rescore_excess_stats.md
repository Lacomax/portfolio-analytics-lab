# verify S1_rescore — "R45 longs earn only market drift; the score's selection adds ~0" — lens: statistics

Verifier (adversarial, statistics lens). Started 2026-10-22 ~23:25 local.
Work dir: recon/work/verify/S1_rescore/excess_stats/ (own subdir; excess_di/, di/, stats/ belong to other verifiers).
Python: C:/Users/user/anaconda3/envs/tradebot/python.exe -B. Inputs read-only: work/S1_rescore/results/<exp>_scored_with_fwd.parquet.

## Claim under test
Excess = signal fwd return minus mean fwd of ALL scored rows in the same (grp, key) cross-section (winsorized per grp/horizon).
Daily ALL longs excess +0.007% (1d), +0.007% (5d), +0.003% [-0.140,+0.156] (10d); raw +0.37% at 10d "matches" unconditional
+0.53%. Intraday longs +0.003% (1b), +0.013% (1d). Shorts ~0 excess; their negative raw (daily 10d -0.81%... file: -0.73%)
"is the drift itself". Daily futures longs underperform other futures 10d -0.43% [-0.75,-0.11].

## Log
- 23:27 R0 REPRODUCED. Copied excess_test.py + analyze.py (md5 identical to S1) into excess_stats/; only changes: input parquet
  read from S1 results (read-only), output CSV + analyze's makedirs redirected to excess_stats/out (diff shown in session).
  Cmd: cd work/verify/S1_rescore/excess_stats && python -B excess_test.py {daily,intraday,us5m,us1h} (4 parallel procs).
  All 4 outputs out/<exp>_r45_excess.csv are BYTE-IDENTICAL (cmp) to S1's results/<exp>_r45_excess.csv.
- Code facts (excess_test.py): uses ALL grid rows (NOT analyze.py's non-overlap subsample); R45 rows are INCLUDED in their own
  cross-sectional mean (shrinks excess by ~(1 - share of R45-same-side names)); pooled per-row weighting (cross-sections with
  many signals weigh more); block bootstrap B=1000 by month (daily) / week (intraday) / day (us5m); p floor 0.001.
- Orientation from the CSV: the claim's "-0.81%" for daily 10d shorts is from the analyze.py rule table (non-overlap rows);
  the excess CSV gives signed raw -0.73%. Raw-vs-unconditional gap is NOT zero: daily 10d longs +0.367% vs +0.529% (-0.16pp);
  shorts' underlying +0.728% vs +0.529% (+0.20pp, adverse). By construction raw = xs_mean-at-signal-times + excess, so the gap is
  a TIMING component (signals cluster at times when the whole cross-section subsequently does worse/better), not drift.

## Alternative specifications — work/verify/S1_rescore/excess_stats/alt_excess.py (B=2000, seed 777)
Cmd: cd work/verify/S1_rescore/excess_stats && python -B alt_excess.py {daily,intraday,us5m,us1h} (4 procs, 59 s) ->
out/<exp>_t1_cells.csv (S1 spec re-bootstrapped + deff + two-way SE + alt blocks), <exp>_t2_variants.csv, <exp>_t3_decomp.csv,
daily_t4_futures.csv, daily_t5_years.csv, daily_futures_<side>_<h>_contrib.csv. Logs alt_<exp>.log.
Then: python -B bh_table.py (out/bh_s1_table.csv, bh_my_table.csv, bh_table.log); python -B timing_robust.py
(out/daily_timing_robust.csv, timing_robust.log).

### V1 Selection excess ~0 (pooled ALL) is ROBUST
- Effective N: daily ALL long 10d n=14,167 rows, 252 cross-sections, 319 symbols, deff 1.9 -> n_eff ~7,600; 1d deff 2.4.
  Intraday ALL long 1b n=20,556, 1,893 x-sections, 209 symbols, deff 2.0 -> n_eff ~10,200; 1d deff 2.1.
- Daily ALL long 10d (S1 +0.003% [-0.140,+0.156]): my B=2000 [-0.138,+0.150]; quarterly blocks [-0.151,+0.164]; half-year
  [-0.176,+0.203]; two-way (month x symbol) SE 0.077% vs bootstrap 0.073% (p 0.97); LOO mean +0.002%; complement (non-R45-long
  rows; R45 longs are ~30% of each x-section) +0.004% [-0.199,+0.217]; rank-based (pct rank - mean) -0.001 [-0.008,+0.006];
  no winsor -0.023%; winsor 1/99 +0.011%, 2.5/97.5 +0.009%; equal weight per cross-section -0.118% [-0.350,+0.116].
  (xs_median benchmark gives longs +0.23% and shorts -0.17%: symmetric = right-skew artefact (mean > median), not skill.)
- Intraday ALL long 1b +0.003% [-0.011,+0.017] / 1d +0.013% [-0.018,+0.047]: monthly blocks [-0.012,+0.018] / [-0.020,+0.049],
  quarterly [-0.015,+0.022] / [-0.023,+0.054]; every benchmark/winsor/weighting variant within +/-0.04%.
- Multiple testing (bh_table.py, 88 distinct cells of S1's excess table; us5m/us1h ALL==us_stock dropped): 6 cells p<0.05 vs
  4.4 expected under the null; 0 survive BH at q=0.10 (bootstrap p or normal p). Smallest p = daily futures 5d long 0.002
  (> BH rank-1 threshold 0.10/88 = 0.0011). With my 98-cell table (+daily 20d) and month x symbol two-way SE: 3 cells p<0.05,
  0 BH survivors. us1h 1d long +0.068% (p 0.02-0.035) is fragile: rank-based +0.004 [-0.003,+0.010], per-x-section EW +0.054%
  [-0.042,+0.154]; and it is below the 0.20% round trip anyway.
- Scope: per-group daily long CIs are too wide to exclude a cost-covering excess for US (10d +0.10% [-0.14,+0.38], 3d +0.12%
  [-0.02,+0.28], RT ~0.20%) and Asia (10d +0.25% [-0.02,+0.51], RT 0.20-0.45%). "Adds ~0" is demonstrated for the pool and EU,
  insufficient evidence for US/Asia daily individually (none BH-significant).

### V2 "Raw matches unconditional / shorts' loss is the drift itself" — statistically CONSISTENT at 1-10d; a per-signal
breadth-timing nuance (lead, not a correction). The stated quantity raw-minus-uncond spans 0 at daily 1-10d for both sides
under every block choice (10d long monthly [-0.435,+0.103], quarterly [-0.378,+0.045], half-year [-0.397,+0.050]; 5d short
monthly p 0.17, quarterly p 0.09). Only the constructed timing sub-term reaches significance, and that evidence is soft:
at 5-10d longs only with 41/21 clusters (longer blocks gave NARROWER CIs than monthly -- atypical; percentile bootstrap with
few clusters under-covers), episodic (10d long negative in 4/11 years), gone with equal weight per cross-section, and found
across many timing cells (horizons x sides x blocks x samples) without multiplicity correction. 20d is an EXTENSION beyond
the claim (S1 excess test stopped at 10d).
Decomposition (alt_excess.py decomp(): raw - pooled uncond = composition + timing + selection, jointly block-bootstrapped,
signed by side; timing = xs mean at signal times minus the group's unconditional mean):
- Daily ALL long 10d: raw-uncond -0.162% [-0.435,+0.103] (monthly) = composition +0.018 + timing -0.183 [-0.411,+0.033] p 0.11
  + selection +0.003. Timing with quarterly blocks [-0.331,-0.050] p 0.005, half-year [-0.325,-0.070] p 0.001; ex-2020 monthly
  p 0.09 / quarterly 0.008; ex-2020&2022 monthly [-0.289,-0.005] p 0.04.
  5d long timing -0.122% (monthly p 0.12; quarterly p 0.007; half-year p<0.001). 20d long timing -0.453% [-0.754,-0.178]
  p<0.001 under every block choice, ex-2020 too (S1's excess test stopped at 10d).
- Daily ALL short (signed): 10d raw -0.728% (excess CSV; the claim's -0.81% is the non-overlap rule table) = drift -0.529 +
  composition -0.014 + timing -0.172 [-0.467,+0.088] (p 0.20) + selection -0.014. At 5d: raw -0.414% = drift -0.221 + timing
  -0.219 [-0.428,-0.030] p 0.024 (quarterly p<0.001) + composition -0.008 + selection +0.033 -> point-estimate split: ~half of
  the 5d short loss sits in the timing term, although raw-minus-uncond itself is n.s. (p 0.17 monthly / 0.09 quarterly). 3d short timing -0.173 [-0.346,-0.013] p 0.035.
- Intraday ALL (1b, 4b, 1d): timing ~0 (|t| <= 0.023%, all CIs span 0); 24b long -0.105% (p 0.12 weekly / 0.05 monthly).
- Mechanism: weighting each cross-section equally (one obs per (grp,key) with >= 1 signal) the timing term vanishes
  (10d long +0.03% [-0.28,+0.32]; 5d short -0.04%) -> it is a BREADTH effect: the more symbols pass R45 long at once, the
  weaker the subsequent group return (and vice versa for shorts). Per signal (trade-weighted) both sides earn less than drift;
  a position-capped book that weights periods ~equally would see ~drift. Consistent with verify_S1_rescore_stats R4 (timing
  IC about -0.10 at 5-10d daily).
- Year view (daily_timing_robust.csv): 10d long timing negative in only 4/11 years (big negatives 2018 -1.8pp, 2022 -2.2pp,
  2026 -0.6pp) -> episodic; 5d short timing negative 7/11 years.

### V3 Daily futures longs "underperform other futures 10d -0.43% [-0.75,-0.11]" — FRAGILE
- Reproduced (my B=2000: -0.433% [-0.743,-0.144]). But VX-FUT (25 of 1,314 signals) carries 52% of the summed negative excess
  (mean -11.9% per 10d signal; out/daily_futures_long_10d_contrib.csv). Symbol jackknife: dropping VX -> -0.163% [-0.456,+0.133]
  p 0.31 (5d: -0.137% [-0.324,+0.058]); dropping VX/NG/CL/HE/LE -> -0.065% [-0.340,+0.213]. Rank-based: -0.014 [-0.032,+0.003]
  n.s. Two-way (month x symbol) SE 0.268% vs bootstrap ~0.15% -> p 0.106 (5d 0.057, 3d 0.092).
- Not in BH survivors (above). 3d/5d/10d use the same decision rows (nested horizons) = one finding.
- Holds when dropping MGC (GC/MGC f_10d corr 0.988: duplicate gold), MET, or all energy; first/last 5y similar (-0.41/-0.46%).
  Complement benchmark (excl. self) -0.57% [-0.98,-0.17]. So: an instrument-specific effect (trend longs on VIX futures after
  vol spikes + contango roll in the unadjusted continuous series), not evidence of general futures anti-selection.

## Verdict (statistics lens): WEAKENED (core "selection adds ~0" CONFIRMED; drift framing and futures detail overstated)
- Confirmed: pooled R45 long/short cross-sectional selection excess ~0 at daily 1-10d and intraday 1b-1d, robust to benchmark,
  winsorization, weighting, block length and month x symbol clustering; deff ~2; 0/88 cells survive BH.
- Nuance (not a correction): at 1-10d raw returns are statistically consistent with drift (raw-minus-uncond CIs span 0 for
  both sides under all block choices). Point estimates sit 0.1-0.2pp below drift through a per-signal breadth-timing term:
  significant for daily 3-5d shorts with monthly blocks (p 0.024-0.035), for 5-10d longs only with quarterly/half-year blocks
  (few clusters, atypically narrower), episodic (4/11 years at 10d long), not significant per cross-section, no multiplicity
  correction -> a lead (consistent with verify_S1_rescore_stats R4 timing IC ~ -0.10). Extension beyond the claim: 20d longs
  timing -0.45pp p<0.001 under every block choice.
- Fragile: futures 10d -0.43% is VX-FUT-driven (drop VX -> -0.16% [-0.46,+0.13]); fails rank-based, two-way clustering
  (p 0.11) and BH.
- Scope: US/Asia daily longs individually cannot exclude a cost-sized excess (upper bounds +0.38%/+0.51%).
Repo check: git -C "<repo>" status --porcelain -> 0 lines, exit 0 (clean).
