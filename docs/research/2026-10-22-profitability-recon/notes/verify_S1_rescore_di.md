# verify_S1_rescore_di — adversarial data-integrity verification of S1_rescore claim (IC ~ 0 at all horizons)

Agent: verifier (lens = data-integrity). Started 2026-10-22 23:15 local. Timebox ~25 min.
Work dir: recon/work/verify/S1_rescore/di/  (isolated: another verifier is concurrently editing files in
recon/work/verify/S1_rescore/ itself, so I do not touch those).

## Claim under test
Production composite score has no predictive power 1 bar .. 20 trading days. Pooled rank IC (non-overlapping, 95% block
bootstrap) intraday ALL 1b +0.003 [-0.013,+0.021], 1d -0.001 [-0.023,+0.019], 20d -0.014 [-0.079,+0.050];
daily 10y 1d -0.005 [-0.033,+0.025], 20d -0.044 [-0.087,+0.001]. n = 117,546 intraday, 71,140 daily.
CS ICs |IC| <= 0.03 for EU, futures, Asia.

## Setup
- Copied S1 originals (md5 identical) score_grid.py / analyze.py / summarize.py into di/; only changes (diff --strip-trailing-cr):
  OUT -> di/scores, RES -> di/results, plus `--every K` (stratified subset = every K-th task in universe order).
  analyze.py still READS S1's scores dir (read-only) so the full analysis can be re-run on S1's full scores.

## Log
- 23:20 di_checks.py intraday (my independent script; cmd: cd work/verify/S1_rescore/di && python -B di_checks.py intraday;
  output results/intraday_di_ic.csv, intraday_di_summary.txt, di_intraday.log):
  * J1 join raw.index[raw_i]==ts: 0 mismatches / 117,546 rows (219 non-empty score files, none missing).
  * J2 duplicate (symbol,ts): 0; identical close series under different symbols: none.
  * Look-ahead: entry bar (i+1) strictly after decision bar for all rows; score window ends at bar i (code: score_grid.py:136).
  * F1 my fwd (open[i+1]->close[i+h]) == S1 f_* columns exactly (max |diff| = 0) for all 8 horizons.
  * F2 calendar span of S1 bar-count horizons sensible: 1d ~20 h median, 5d ~164 h, 20d ~670 h (all groups).
  * Alternative specs, ALL pooled composite IC (my greedy per-symbol thinning, weekly blocks, B=2000):
    base 1b +0.003 [-0.012,+0.020], 1d -0.004 [-0.025,+0.017], 20d -0.026 [-0.073,+0.019]   (S1: +0.003 / -0.001 / -0.014)
    24b base -0.047 [-0.084,-0.014]  <- CI EXCLUDES 0 (S1's key-aligned thinning: -0.022 [-0.064,+0.018], n 14,124 vs my 19,923)
    24b overlap -0.030 [-0.061,-0.000]; 24b tails(|score|>=45) -0.058 [-0.112,-0.006]; 24b excess -0.026 [-0.047,-0.005]
    20d overlap (13-week blocks) -0.033 [-0.053,-0.010]  <- CI excludes 0
    cc (close[i]->close[i+h]) and sess (d-th session close) specs: same picture, all |IC| <= 0.048, mostly negative.
    Asia: consistently NEGATIVE (base 3d -0.077 [-0.115,-0.040], 10d -0.090 [-0.145,-0.032]; overlap 5d/10d CI < 0).
  => no positive IC anywhere; but "flat at ~0, no predictive power" is slightly overstated: weak NEGATIVE (contrarian)
     IC at multi-day horizons is detectable under reasonable alternative thinning (|IC| 0.03-0.05 ALL, up to 0.09 Asia).
- 23:25 RE-EXECUTION (exactly what I ran, from work/verify/S1_rescore/di/):
  * python -B score_grid.py intraday --workers 3 --every 8  -> 28 tasks (EU 18, futures 5, Asia 3, EM 1, CFD 1), 14,168 rows
    python -B score_grid.py daily --workers 3 --every 8     -> 42 tasks (EU 21, US 14, futures 2, Asia 3, EM 1, CFD 1), 9,237 rows
    python -B compare_scores.py intraday|daily -> 0 cell mismatches, max numeric diff 0.0 vs S1 score files (scoring is deterministic
    and exactly reproducible; results/<exp>_rescore_compare.csv). Full re-score NOT done (timebox; 4-worker cap): subset = every 8th task.
  * python -B analyze.py intraday|daily (S1 code, reading S1's full score files) + summarize.py -> ic/cs_ic/rule/decile CSVs identical
    to S1's (max abs diff 0.0). Claimed numbers reproduced exactly: intraday ALL 1b +0.0035 [-0.0126,+0.0207] n=117,539 140 blocks;
    1d -0.0015 [-0.0231,+0.0194]; 20d -0.0140 [-0.0788,+0.0497] n=4,994 123 blocks; daily 1d -0.0052 [-0.0330,+0.0246] n=71,140;
    20d -0.0436 [-0.0872,+0.0011] p=0.058 n=26,057. Daily blocks = 121 (claim says 119; trivial).
- 23:32 di_checks.py daily: J1 0 mismatches / 71,140; J2 0 dupes, no identical series; entry after decision; F1 exact.
  Alternative specs ALL daily (my greedy thinning, monthly blocks; overlap = quarterly blocks):
    base   1d -0.005 [-0.035,+0.024] 5d -0.025 [-0.055,+0.007] 10d -0.023 [-0.050,+0.003] 20d -0.033 [-0.067,-0.000]
    cc     1d -0.041 [-0.073,-0.010] 3d -0.042 [-0.077,-0.008] 5d -0.039 [-0.068,-0.009] 10d -0.031 [-0.059,-0.004] 20d -0.040 [-0.075,-0.005]
    excess 1d..20d -0.001..-0.005, CIs about +/-0.02  (pure cross-sectional selection: zero)
    overlap 20d -0.031 [-0.055,-0.008]; tails(|score|>=45) 10d -0.035 [-0.067,-0.001], 20d -0.050 [-0.092,-0.005]
    EU daily base 10d -0.031 [-0.063,-0.001], 20d -0.046 [-0.082,-0.009] (S1 also: -0.031 / -0.068, CI excl. 0)
  => Data pipeline clean. But the composite is not inert: its market-timing (time-series) part is weakly CONTRARIAN
     (IC -0.03..-0.05 at 10-20d; close-to-close -0.03..-0.04 at all daily horizons, mostly the close[i]->open[i+1] reversal,
     untradeable because the score uses close[i]). Selection (excess) IC is zero.
- CS IC wording check (S1 results/*_cs_ic.csv): |CS IC| > 0.03 in 4/24 intraday cells (Asia 10d -0.114 [-0.204,-0.022],
  futures 10d +0.100 [+0.004,+0.196], futures 24b -0.045, futures 20d -0.063) and 1/20 daily (futures 20d -0.049).
  The claim's "|IC| <= 0.03 for EU, futures and Asia" is literally false (S1's own note lists the exceptions); they are
  k=34-40 cross-sections, opposite signs, consistent with noise.
- Survivorship/selection: universe = today's validated watchlist; scripts/weekly_symbol_validator.py keeps symbols whose
  in-sample backtest of the (default) UnifiedSignalScorer over 2y 1h / 2y 1d data has PF >= 1.0, WR >= 35%, >= 10 trades
  (lines 67-74, 405-460). That is selection IN FAVOUR of the score over roughly the same window -> bias would inflate IC;
  IC is still ~0/negative, so this bias makes the null conclusion conservative, not wrong. No delisted names (unfixable here).
- 23:40 Multiple testing + block sanity (advisor): BH q=0.10 over all 140 ALL/ALL_noCFD alternative-spec cells
  (results/intraday_di_ic.csv + daily_di_ic.csv): 0 significant (min p 0.002). Of the 70 ALL cells, 65 have a negative point
  estimate; the largest positive one is +0.008. Overlap blocks: intraday 20d has only 12 (13-week) blocks, so its CI
  (-0.033 [-0.053,-0.010]) is not trustworthy. Intraday 24b overlap has 36 blocks, borderline (-0.030 [-0.061,-0.000]).
  Daily 20d overlap has 41 quarterly blocks: -0.031 [-0.055,-0.008].
  Thinning sensitivity: intraday futures 10d is +0.088 [-0.025,+0.179] with S1's key-aligned thinning and -0.054 [-0.129,+0.019]
  with my greedy thinning (sess spec -0.079), so isolated positive cells depend on the subsampling and are noise.

## VERDICT: WEAKENED (reran = true)
Numbers and data pipeline:
- Every claimed number reproduces exactly.
- I found no data-integrity defect: joins, duplicates, look-ahead, horizon alignment, timezones and labels all check out.
- Scoring is deterministic.

Overstatements in the wording:
1. "No predictive power ... flat at ~0" is too strong.
   - No spec, horizon or group shows a positive pooled IC.
   - The composite ranges from inert to mildly CONTRARIAN: pooled ALL IC is <= about 0.05 in size, nearly always negative at multi-day horizons, and down to -0.07..-0.09 in Asia, CFD and EU-daily cells.
   - None survives BH.
   - The pure cross-sectional selection IC (excess spec) is about 0 with CIs of about +/-0.02 (daily). This is the strongest confirmation of "no selection edge".
2. "CS ICs |IC| <= 0.03 for EU, futures, Asia" is literally false in 5/44 cells.
   - These exceptions are opposite-signed and rest on only k=34-40 cross-sections.
3. Daily uses 121 monthly blocks, not 119 (trivial).

The direction of the overstatement does NOT favour an edge.

Repo check: `git -C <repo> status --porcelain` printed nothing (0 lines, exit 0), so the repo is clean.
