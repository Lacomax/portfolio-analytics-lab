# verify_S1_rescore_excess_di — adversarial data-integrity check of S1 claim "R45 longs earn only drift; selection adds ~0"

Agent: verifier (lens = data-integrity). Started 2026-10-22 23:24 local. Timebox ~25 min.
Work dir: recon/work/verify/S1_rescore/excess_di/ (isolated; other verifiers use di/, stats/, ... in the same parent).
Python: "C:/Users/user/anaconda3/envs/tradebot/python.exe" -B.

## Claim under test (from S1_rescore)
R45 longs earn only market drift; the score's selection adds about 0. Excess = fwd - mean fwd of all scored rows in the
same (grp, key) cross-section. Daily ALL longs excess +0.007% (1d), +0.007% (5d), +0.003% [-0.140,+0.156] (10d); raw
+0.37% at 10d "matches" unconditional +0.53%. Intraday longs +0.003% (1b), +0.013% (1d). Shorts ~0 excess; their negative
raw (daily 10d -0.81%) is drift. Daily futures longs underperform other futures 10d -0.43% [-0.75,-0.11].

## Setup
- excess_test_orig.py / analyze.py copied from work/S1_rescore (md5 identical: 6c16481e..., 551c10ff...).
- excess_test_rerun.py = orig with only (a) sys.path -> my copy of analyze.py, (b) output CSV -> excess_di/out/.
  Reads S1's results/<exp>_scored_with_fwd.parquet read-only.

## Log
- 23:25 Data facts: daily ts are date labels at 00:00 UTC (e.g. 4063.T 2016-10-31 00:00+00:00) -> busday key = trading
  date; dup (symbol,ts) = 0 and dup (symbol,key) = 0 in all 4 parquet files (peek.py).
- 23:26 REPRODUCED EXACTLY: excess_test_rerun.py daily|intraday|us5m|us1h -> out/<exp>_r45_excess.csv vs S1's
  results/<exp>_r45_excess.csv: same shape, max |diff| over all numeric cols = 0.0 for all 4 (cmp.py).
  Note: claim's "shorts daily 10d raw -0.81%" is analyze.py's non-overlap rule table; the excess-test sample gives -0.728%.
- 23:27 Alignment (align.py -> out/align.log): daily: every (grp,key) = exactly 1 date, ALL 71,140 daily decisions are
  MONDAYS (10 busdays = 2 weeks, key%10==0) -> results cover Monday-close decisions only (undisclosed sampling restriction).
  Intraday within-(grp,key) timestamp span: european median 1.0 h (max 4), futures <= 3 h, asian median 13.5 h (emerging
  1h series merged into 'asian' sit 13-20 UTC vs Asia 0-6 UTC), cfd median 13.5 h; us5m median 0.58 h, p99 3.2 h, max
  3.9 h (key = day*78 + cumcount -> missing 5m bars shift ranks); us1h ~0. Labels clean (quality/direction values exact,
  sign(score) consistent with direction; 0 NaN scores/vix_prev).
- 23:28 ALT SPECS (excess_alt.py <exp> -> out/<exp>_alt.csv, out/alt_<exp>.log), daily ALL R45 long excess %:
  10d base +0.003 [-0.133,+0.152] | loo +0.002 | vs_non-R45 +0.001 [-0.202,+0.196] | nowins -0.023 | exact_ts +0.003 |
  twoway(symbol-demeaned) -0.038 [-0.172,+0.118] | rank -0.0014 [-0.0085,+0.0054] (rank units) -> ROBUST ~0.
  (median spec +0.229 [+0.058,+0.397] is a skew artefact: E[fw - xs_median] > 0 for any row; rank spec is the fair
  distribution-free version and is ~0.) Same for 1d/3d/5d and shorts. Intraday ALL 1b/1d long: all specs ~0
  (1d exact_ts +0.018 [-0.015,+0.049]). us5m 1b long -0.022 robust incl. exact_ts -0.021 [-0.039,-0.005] and rank.
- 23:28 TIMING (gap the claim calls "matches drift"): within-group timing = mean xs_mean at R45 rows minus group mean.
  daily ALL long 10d -0.183% [-0.391,+0.020], 5d -0.122, 3d -0.096; short 5d -0.219 [-0.432,-0.023], 3d -0.173
  [-0.342,-0.012]. Both sides pooled (futures_probe.py): 1d -0.014 [-0.065,+0.034], 3d -0.124 [-0.244,-0.015] p .022,
  5d -0.157 [-0.305,-0.012] p .035, 10d -0.179 [-0.397,+0.017] p .07 (overlapping horizons; none survive Bonferroni x4).
  => R45 signals earn drift MINUS ~0.1-0.2%/3-10d of adverse market timing (weak evidence), not "exactly drift".
- 23:31 FUTURES SUB-CLAIM (futures_probe.py -> out/futures_probe.csv/.log): VX-FUT's data series is SPOT ^VIX (universe
  yahoo_ticker), not a futures price. Its 25 R45 longs average -11.9% excess over 10d = 52% of the summed excess of all
  1,314 futures R45 longs. Excluding VX-FUT: 10d -0.163% [-0.465,+0.139], 5d -0.137 [-0.333,+0.057], 3d -0.101
  [-0.270,+0.054] (all n.s.). LOSO: 34/35 keep CI < 0; only dropping VX-FUT removes it. Rank spec (with VIX) 10d -0.0149
  [-0.0310,+0.0028] n.s.; median n.s. Asset-class cross-sections excl. VIX: 10d -0.188 [-0.375,-0.010] (borderline),
  3d/5d n.s. Roll/gap screen (drop windows with |open/prev close-1| > max(4x median,1%)): 10d -0.242 [-0.515,+0.008].
  => "futures longs underperform other futures" is a single-proxy artefact (spot-VIX mean reversion), not robust.
- 23:33 JOIN / LOOK-AHEAD (join_check.py -> out/join_check.log), own loader: daily 71,140 rows and us5m 39,896 rows:
  raw.index[raw_i] != ts: 0; entry bar strictly after decision bar: all rows; recomputed close[i+h]/open[i+1]-1 equals
  S1's f_* exactly (max |diff| 0.0) for daily 1/3/5/10d and us5m 1/4/24b. us5m: 99.0% of rows sit at the modal ts of
  their key (the 3.9 h max span affects ~1%). (Intraday joins were checked by the sibling di verifier: 0 mismatches.)
  VX-FUT daily file = data/ohlcv/1d/_VIX.parquet (spot index 1990-2026); its rows with score >= 45 average f_10d -6.6% (n 40).
- Survivorship: universe = today's validated watchlist applied 10 years back (no delisted names; names pruned after bad
  live results). Survivors trended up, which biases a trend-following score TOWARD long excess -> the ~0 is conservative;
  survivorship cannot be hiding a long edge.

## VERDICT: WEAKENED (core reproduced exactly; the claim errs on the generous side; one sub-bullet is an artefact)
- HOLDS: cross-sectional selection excess of R45 longs and shorts ~0 reproduces bit-for-bit and survives every alternative
  spec (loo, vs non-R45 names, no winsorization, rank units, exact-timestamp cross-sections, symbol-demeaned). Joins,
  look-ahead and forward returns clean.
- CORRECT 1: "raw +0.37% matches unconditional +0.53%" / "earn only drift" is too generous: the 0.16 pp gap is adverse
  market timing (long 10d -0.18% [-0.39,+0.02]; both sides 3d -0.12% [-0.24,-0.02], 5d -0.16% [-0.31,-0.01], 10d -0.18%
  [-0.40,+0.02]; overlapping horizons, weak evidence). R45 signals earn drift MINUS ~0.1-0.2% per 3-10d. This makes the
  no-edge conclusion STRONGER, not weaker.
- CORRECT 2: "daily futures longs underperform other futures 10d -0.43% [-0.75,-0.11]" is a single-proxy artefact: VX-FUT
  is scored and priced on SPOT ^VIX (mean-reverting, not a futures price); 25 VX longs = 52% of the summed excess; without
  VX-FUT 10d -0.16% [-0.47,+0.14], 5d -0.14%, 3d -0.10% (all n.s.); rank spec n.s. even with VX; only 1 of ~8 specs
  (asset-class cross-sections excl. VX, 10d -0.19% [-0.38,-0.01]) stays borderline.
- CORRECT 3: the "-0.81%" daily short 10d raw is from analyze.py's non-overlap rule table; the excess-test sample gives -0.73%.
- CAVEATS: daily sample = Monday-close decisions only (cancels in same-date excess, but restricts S1's raw numbers);
  "same timestamp" is "same key": intraday asian (EM merged) and CFD cross-sections span a median 13.5 h; exact-ts
  regrouping gives the same answer.

## Commands (all from recon/work/verify/S1_rescore/excess_di, python = tradebot env, -B)
- excess_test_rerun.py daily|intraday|us5m|us1h -> out/<exp>_r45_excess.csv, out/rerun_<exp>.log
- cmp.py (rerun vs S1 CSVs) ; peek.py ; align.py -> out/align.log ; labels.py -> out/labels.log
- excess_alt.py daily|intraday|us5m|us1h -> out/<exp>_alt.csv, out/alt_<exp>.log
- futures_probe.py -> out/futures_probe.csv, out/futures_probe.log (incl. both-sides timing)
- join_check.py -> out/join_check.log
- Repo check 23:35: git -C <repo> status --porcelain -> 0 lines, exit 0 (clean). This verifier wrote only under recon/work/verify/S1_rescore/excess_di/ and this notes file.
