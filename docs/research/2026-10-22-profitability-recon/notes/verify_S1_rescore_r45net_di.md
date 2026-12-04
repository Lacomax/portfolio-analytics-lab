# verify S1_rescore — claim "R45 net: gross edge >= realistic IBIE cost excluded at 1 bar..10 trading days" — lens: data-integrity

Verifier work dir: recon/work/verify/S1_rescore/di_r45net/ (copies of S1 analyze.py, summarize.py, extra_metrics.py,
excess_test.py; only the output dir RES was redirected to di_r45net/results). Started 23:17 local 2026-10-22.
Note: another verifier is concurrently using recon/work/verify/S1_rescore/ (root and di/); I do not touch those files.

## Log
- 23:19 REPRODUCED. Copies of S1 analyze.py/summarize.py/extra_metrics.py (diff vs originals: identical except RES dir,
  CRLF->LF) run on S1's scores/ parquet (not re-scored):
  cd work/verify/S1_rescore/di_r45net && PY=-B analyze.py intraday && summarize.py intraday && extra_metrics.py intraday
  (same for daily). All 12 compared outputs (rule, breakeven_ic, summary, persistence, cs_ic, decile x intraday/daily) are
  BYTE-IDENTICAL to S1's results (seeded RNG 20261022). PRIMARY numbers in the claim match the files.
- 23:25 Per-group R45 rows (S1's own rule.csv, re-generated): exclusion (net upper bound < 0) is a POOLED result.
  Futures (cost ~0.04% RT) are NOT excluded at intraday 4b/1d/3d/5d (net hi +0.04/+0.07/+0.25/+0.38%) nor daily 1d/3d
  (+0.03/+0.06%); intraday futures 10d R45 is net POSITIVE +0.86% [+0.07,+1.83] (n=304, 50 blocks; one cell of many).
  Stocks: EU intraday excluded to 3d (3d hi -0.08%); Asia intraday only to 1d (3d hi +0.21%); US daily only 1d (3d +0.05%).
  Labels clean: quality {EXCELLENT,GOOD,FAIR,POOR}, direction 5 labels; 0 duplicate (symbol, ts) rows in either experiment.
- 23:40 STRESS (stress.py <exp> -> results/<exp>_stress.csv; same non-overlap mask + winsorization as analyze.py, code
  copied). Net upper CI bound (%) of PRIMARY (R45, ALL, both sides) per variant:
  V0 baseline B=1000 seed1 | V1 B=5000 | V2 coarse blocks (intraday month / daily quarter) | V3 no winsorization |
  V4 two-way (time-block x symbol) pigeonhole | V5 F2 Tiered no-slippage costs (stocks -0.10pp, futures 0.01%) |
  V6 live long/short mix 91/9. kstar = gross_hi / realistic cost.
  intraday 1b : -0.212 -0.211 -0.208 -0.207 -0.204 -0.122 | V6 -0.200 | kstar 0.10  ROBUST
  intraday 4b : -0.151 -0.139 -0.127 -0.106 -0.129 -0.058 | V6 -0.143 | kstar 0.36  ROBUST
  intraday 1d : -0.170 -0.165 -0.158 -0.131 -0.157 -0.079 | V6 -0.166 | kstar 0.31  ROBUST
  intraday 3d : -0.040 -0.037 -0.025 +0.008 -0.023 +0.078 | V6 -0.017 | kstar 0.82  FRAGILE (fails V3, V5)
  daily 1d    : -0.150 -0.150 -0.141 -0.146 -0.141 -0.055 | V6 -0.126 | kstar 0.32  ROBUST
  daily 3d    : -0.141 -0.133 -0.115 -0.114 -0.121 -0.030 | V6 -0.054 | kstar 0.36  ROBUST
  daily 5d    : -0.132 -0.134 -0.126 -0.098 -0.104 -0.033 | V6 +0.045 | kstar 0.41  robust except live long mix
  daily 10d   : -0.034 -0.032 -0.070 -0.035 -0.004 +0.073 | V6 +0.340 | kstar 0.85  FRAGILE (fails V5, V6; V4 ~0)
  (S1's own 3d intraday n_hi -0.019 vs my -0.040 at another seed: MC noise ~0.02pp at B=1000.)
  Per group (V0): futures (cost 0.035-0.042%) NOT excluded at intraday 4b..20d and daily 1d/3d/10d/20d; excluded at
  intraday 1b and daily 5d only at baseline (fail V3/V5). US daily (cost 0.20%): excluded at 1d only at baseline, fails V5
  (+0.024). EU intraday 1b/4b/1d and EU daily 1d..20d are robust under all V0-V5.
- 23:33 DATA-INTEGRITY CHECKS (di_checks.py <exp> -> di_<exp>.log, results/<exp>_di_*.csv; align_fix.py -> align_fix.log):
  * raw_i -> ts alignment (tz-safe, independent pyarrow load, groupby-last dedupe): 0 misaligned of 117,546 / 71,140 rows.
    (di_checks.py's first alignment count flagged every row: checker bug, tz-aware vs naive compare; fixed in align_fix.py.)
  * forward returns recomputed independently (entry open[i+1], exit close[i+h]): max |diff| = 0.0 at every horizon, 0 NaN-
    pattern mismatches. 0 duplicate (symbol, ts). Labels clean.
  * time gaps: intraday entry delay median 4h, 99.9% <= 4.7 days; R45 rows with 10d window > 21 calendar days: 176/35,340
    (CT-FUT cotton data holes, SAND.ST/ABB.ST Christmas) -> immaterial. Daily: R45 10d windows > 21 cal days: 21.
  * VIX: my recomputation (last ^VIX close dated strictly before the decision's UTC date) equals S1's vix_prev on all rows;
    lag 1-4 days -> no look-ahead.
  * DAILY GRID IS MONDAY-ONLY: busday_count from 2000-01-03 (a Monday) with g = 10 => 100% of the 71,140 daily decisions
    are Monday closes (entry Tuesday open). Not look-ahead, but a weekday-restricted sample -> re-scoring on Thursdays
    (score_grid_thu.py, key % 10 == 3) to test it.
  * dividends (intraday bars split-adjusted only): signed dividend correction of the PRIMARY mean = +0.000/+0.004/+0.002/
    +0.010/+0.019/+0.013 pp at 1b/4b/1d/3d/5d/10d (long +0.034pp at 3d, short -0.023pp) -> cannot flip any cell.
  * extreme rows: VX-FUT roll jumps (mean flagged gap +2.8%), VIV.PA 2024-12-13 short f_1d -70.7% (Vivendi demerger, not
    adjusted in intraday bars), BMA/GGAL Argentina, NUAI/BBAI/crypto miners in daily. Winsorization clips them; removing
    them (|f| > 25%, VX-FUT, VIV.PA) makes the net MORE negative (dropped rows have signed mean +0.5..+1.8%).
    Intraday 3d: winsor -0.230 [-0.410,-0.046]; raw -0.213 [-0.404,-0.012]; raw-clean -0.219 [-0.406,-0.031] (seed 11).
    Daily 10d: winsor -0.299 [-0.562,-0.018]; raw -0.299 [-0.564,-0.019]; raw-clean -0.334 [-0.565,-0.097].
    => stress V3 (+0.008) at intraday 3d was MC noise + bad rows; the cell is marginal (upper bound -0.05..+0.01 by seed/spec).
  * futures intraday 10d R45 (+0.90% gross, n=304, 35 symbols): not a roll artifact (gap-neutralised +1.08%), not one
    contract (ex top-2 HO/CL +0.63%, leave-one-out +0.75..+1.02%); energy-heavy; NOT replicated in 10y daily futures 10d
    (-0.12% [-0.48,+0.24]) -> period-specific single cell.
- 23:41 THURSDAY RE-SCORE (score_grid_thu.py daily --workers 4: S1's score_grid.py with ONLY the daily grid phase changed,
  key % 10 == 3 -> 100% Thursday decisions; 75,531 decisions, 719 s; then analyze_thu.py daily / summarize_thu.py daily;
  compare_thu.py -> results_thu/compare_mon_thu.csv; pooled_mon_thu.py -> results_thu/pooled_mon_thu.csv).
  PRIMARY (R45, ALL, both, net realistic), Monday grid (S1) vs Thursday grid vs both phases pooled (monthly blocks):
    1d : -0.222 [-0.291,-0.150] | -0.201 [-0.283,-0.130] | -0.211 [-0.263,-0.158]  excluded (low-cost hi -0.065)
    3d : -0.282 [-0.435,-0.135] | -0.221 [-0.367,-0.082] | -0.251 [-0.343,-0.156]  excluded (low-cost hi -0.064)
    5d : -0.307 [-0.497,-0.127] | -0.105 [-0.295,+0.094] | -0.203 [-0.342,-0.057]  excluded only at realistic cost (low-cost +0.036)
    10d: -0.299 [-0.586,-0.028] | +0.036 [-0.252,+0.352] | -0.131 [-0.367,+0.111]  NOT excluded
    20d: -0.487 [-1.189,+0.220] | -0.547 [-1.246,+0.172] | -0.517 [-1.190,+0.095]  NOT excluded
  Thursday gross 10d +0.260% [-0.032,+0.570] (US +0.69% [+0.08,+1.29]); longs 10d gross +0.74% [+0.35,+1.16] (drift).
  => S1's daily 10d exclusion (-0.30% [-0.59,-0.03]) is an artifact of the Monday-only grid phase: REFUTED as a robust
     finding. Daily 5d also not excluded on the Thursday grid.

## TL;DR (verifier, data-integrity lens) — verdict: WEAKENED
1. Reproduced exactly: my copies of analyze/summarize/extra_metrics on S1's scores give byte-identical outputs; forward
   returns recomputed independently (max |diff| 0.0), raw_i->ts aligned (0 misaligned, tz-safe), 0 duplicate (symbol, ts),
   labels clean, VIX lag 1-4 days (no look-ahead), dividend bias <= 0.02pp, data holes immaterial, winsorization justified
   (extremes are data artifacts: Vivendi demerger, VX-FUT roll jumps; removing them makes nets MORE negative).
2. Daily grid is Monday-only (busday_count from a Monday, g = 10). Re-scoring on Thursdays with the production scorer:
   daily 10d net +0.04% [-0.25,+0.35]; both phases pooled -0.13% [-0.37,+0.11] -> the daily 10d exclusion does not hold.
3. Robust core (all variants: B, seeds, coarse blocks, no-winsor clean, two-way bootstrap, both daily phases): intraday
   1b/4b/1d and daily 1d/3d. Marginal: intraday 3d (upper bound -0.02..-0.05% by seed; +0.08% with F2 Tiered no-slippage
   cost), daily 5d (excluded on Monday and pooled grids at realistic cost, not on Thursday, not at low cost).
4. The pooled exclusion is carried by stocks (mainly EU, cost ~0.26%). For CME futures (cost ~0.04%) the data never
   exclude an edge >= cost robustly (intraday futures 10d even +0.86% [+0.07,+1.83] net: not a roll artifact, not one
   contract, but not replicated in 10y daily futures). US daily: excluded only at 1d. Scope: R45 = live-period gate; the
   v3.141.0 fee gates now block EU stocks, so the robust EU part no longer describes what the current gate admits.
Not done (timebox): intraday grid-phase test; near-duplicate (ADR/local) check (dup_surv.py written, not run).
- Break-even IC sub-claim (results/<exp>_cs_ic.csv vs <exp>_breakeven_ic.csv): at 1d, stock break-evens are 0.042-0.117
  (not "0.04-0.07": daily EU 0.091, Asia 0.117) vs observed CS-IC upper bounds 0.022-0.037 -> holds at 1d. At 3-5d the US
  break-evens (0.020/0.015) and daily Asia 5d (0.039) lie inside the CS-IC CIs; futures break-evens 0.003-0.011 always inside.
- Costs: cost_rt matches the claim (EU 0.24%, US 0.20%, futures 0.03%); realised group means EU ~0.26% (.L/.SW/Nordic
  higher), futures 0.035-0.042% (MET-FUT 0.32% mixed in). FR/IT/ES FTT and UK SDRT omitted -> conservative for the claim.
- Note: di_intraday.log / di_daily.log "misaligned 117546/71140" is a checker bug (tz-aware vs naive); align_fix.log has
  the corrected count (0).
- Grid-phase caveat wording: Monday-vs-Thursday 10d gap is ~1.2 SE, so this is grid-phase sensitivity, not a demonstrated
  weekday effect.
- Repo: git status --porcelain -> empty (0 lines) at 23:42.
