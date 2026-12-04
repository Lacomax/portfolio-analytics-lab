# verify S1_rescore — statistics lens (adversarial)

Claim under test: "production composite score has no predictive power at any horizon 1 bar..20 trading days; pooled
rank IC flat ~0, no peak" (intraday ALL 1b +0.003 [-0.013,+0.021], 1d -0.001 [-0.023,+0.019], 20d -0.014 [-0.079,+0.050];
daily 1d -0.005 [-0.033,+0.025], 20d -0.044 [-0.087,+0.001]).

Work dir: recon/work/verify/S1_rescore/ (copies of S1 analyze.py / summarize.py / score_grid.py with output paths
redirected to verify/S1_rescore/{results,scores}; inputs = S1's cached scores, read-only).
Python: C:/Users/user/anaconda3/envs/tradebot/python.exe -B

## Log
- 23:15 copied scripts; started (background) analyze+summarize intraday, analyze+summarize daily, and a re-score spot check
  (score_grid.py intraday --limit 3 --workers 2; daily --limit 4 --workers 2) to compare against S1's cached score parquets.
- Initial read of S1 outputs: daily ALL IC is negative at every horizon 3d..20d (-0.023, -0.025, -0.023, -0.044), EU daily
  5d/10d/20d CIs exclude 0 (S1 notes say so too); 1d/3d/5d/10d daily use the SAME decision points (g=10 business days), so
  the sign pattern across horizons is not independent. BH in summarize.py uses bootstrap p with floor 1/B = 0.001 while the
  BH k=1 threshold over 175-184 cells is 0.10/175 = 0.00057 -> coarse p-values (check whether this matters).

## Results
### R1 Reproduction (DONE)
- `cd recon/work/verify/S1_rescore && python -B analyze.py intraday && python -B summarize.py intraday` (50 s) and the same
  for `daily` (44 s), inputs = S1's cached scores/: ALL 14 result CSVs + both summary.txt are BYTE-IDENTICAL to S1's
  (cmp). Headline numbers reproduce exactly (intraday ALL 1b +0.0035 [-0.0126,+0.0207], 1d -0.0015 [-0.0231,+0.0194],
  20d -0.0140 [-0.0788,+0.0497]; daily 1d -0.0052 [-0.0330,+0.0246], 20d -0.0436 [-0.0872,+0.0011]).
- Scoring spot check: `python -B score_grid.py intraday --limit 3 --workers 2` and `daily --limit 4 --workers 2` (copies
  writing to verify/S1_rescore/scores): 4063.T, 4519.T, 4661.T (intraday 1h) and + 6098.T (daily) re-scored with the
  production scorer -> identical timestamps, max |diff| = 0.0 on score/components/rr/stop/target, quality and
  valid_signal identical. (Only Asian .T series checked: first in universe order; EU/futures/CFD scoring not re-run.)

### R2 Effective N (from ic.csv; design effect = (bootstrap SE / iid SE)^2, SE_boot = (hi-lo)/3.92)
- intraday ALL: 1b n=117,539 deff 8.5 -> n_eff ~13,900 | 1d n=84,497 deff 10.0 -> ~8,500 | 10d n=8,787 deff 7.9 ->
  ~1,100 | 20d n=4,994 deff 5.4 -> ~930 (blocks 140/140/138/123).
- daily ALL: 1d n=71,140 deff 15.3 -> ~4,600 | 10d n=60,023 deff 10.4 -> ~5,800 | 20d n=26,057 deff 13.2 -> ~2,000 (121/120 blocks).
- Red flag: intraday deff FALLS from ~10 (1d) to 5.4 (20d) although 20d forward windows (~4 weeks) span several weekly
  blocks -> weekly blocks probably too short at 10-20d (cross-block overlap between schedule groups); tested in R4.

### R3 Multiple testing (BH with finer p) — S1's 0/184 and 0/175 are NOT a p-resolution artifact
- Normal-approx p = 2*sf(|ic|/SE_boot) over the same exploratory cells: BH q=0.10 -> intraday 0/184, daily 0/175 (same as
  S1). Raw p<0.05: intraday 20/184 (null expectation 9.2), daily 11/175 (8.8); cells are strongly correlated (components
  vs composite, nested horizons), so the excess count is not a valid test. Smallest p: intraday CFD 1d c_volatility
  0.0023; daily EU 20d composite 0.0049, EU 20d c_trend 0.0055, emerging 20d 0.013. ALL nominal-significant cells point the
  same way: trend/momentum/volatility/composite NEGATIVE, reversion POSITIVE (contrarian).
- Headline ALL composite with normal p: intraday all p >= 0.30; daily 1d 0.72, 3d 0.20, 5d 0.11, 10d 0.083, 20d 0.053.
- CS-IC sub-claim "|IC| <= 0.03 for EU, futures, Asia" is literally false for 2 intraday cells: Asia 10d -0.114
  [-0.204,-0.022] (40 x-sections), futures 10d +0.100 [+0.004,+0.196] (34); also futures 24b -0.046, futures 20d -0.063,
  daily futures 20d -0.049 (CIs span 0). S1's notes list them; the claim's evidence bullet dropped them. Opposite signs,
  few x-sections, do not survive multiplicity -> do not change the headline.

### R4 Alternative specifications — work/verify/S1_rescore/alt_specs.py
Cmd: `cd recon/work/verify/S1_rescore && python -B alt_specs.py daily` and `... intraday` (reads the byte-identical
results/<exp>_scored_with_fwd.parquet; replicates analyze.py non-overlap selection + ALL within-group ranks; block
bootstrap B=2000). Output: results/{daily,intraday}_alt_specs.csv, logs alt_daily.log / alt_intraday.log.
Daily ALL (S1 monthly blocks: 5d -0.025 [-0.057,+0.006], 10d -0.023 [-0.047,+0.004], 20d -0.044 [-0.087,+0.001]):
- longer blocks do NOT widen the CIs (no sign of under-stated SE): 10d quarterly [-0.043,-0.004], half-year
  [-0.044,-0.003]; 20d quarterly [-0.085,-0.004], half-year [-0.076,-0.013] (21-40 clusters -> treat as indicative).
- all grid rows (both phases, overlapping windows), quarterly blocks (40): 10d -0.019 [-0.040,-0.001] p 0.035;
  20d -0.031 [-0.055,-0.009] p 0.003. Phase check 20d: offset 0 (S1) -0.044, offset 1 -0.013.
- year jackknife (drop each calendar year): 10d IC range [-0.029,-0.017]; 20d [-0.055,-0.033]; ex-2020H1 20d -0.040.
- half-years (S1's own daily_half.csv): ALL 10d 17/21 negative (sign test p 0.007), 20d 18/21 (p 0.001); EU 20d 19/21.
  => S1's "half-year ICs flip sign ... no stable regime" is wrong for daily 10-20d: the sign is stably NEGATIVE.
- decomposition: cross-sectional part ~0 (5d +0.004, 10d +0.008, 20d +0.008, all n.s.); TIMING part (per (grp,key) mean
  score rank vs mean fwd rank, 1,017-1,191 units) 5d -0.098 [-0.163,-0.033], 10d -0.105 [-0.173,-0.036] (quarterly
  blocks), 20d -0.120 [-0.246,+0.002]; EU 20d -0.262 [-0.421,-0.101]. The negative pooled IC is a market-level
  contrarian effect: a high average score in a group precedes lower 5-20d group returns.
- traded region |score| >= 45: 10d -0.035 [-0.068,-0.004], 20d -0.057 [-0.115,-0.001]; EU 20d -0.084 [-0.144,-0.023].
- EU daily 10d/20d excludes 0 under every spec (S1 blocks, Q, H, all-grid, ex-2020H1).
Intraday ALL:
- 1b / 1d: ~0 under every spec (monthly/quarterly/half-year blocks, all-grid, phases: 1d -0.0015/-0.0011, tail45, ex-2020).
  Robust bound |IC| <~ 0.025. BUT the ~0 pooled IC hides two opposite parts: cross-sectional 1b +0.013 [+0.002,+0.024]
  and timing 1b -0.055 [-0.095,-0.016], 1d -0.057 [-0.105,-0.013] (both tiny vs the 1b-1d break-even IC >= 0.065).
- 20d: S1's -0.014 is the LEAST negative of 30 phase offsets (range [-0.103,+0.002], median -0.040); all-grid overlap
  -0.033 [-0.060,-0.002] (only 11 quarterly clusters -> unreliable). 10d: phases [-0.029,+0.018], median -0.004;
  all-grid -0.030 [-0.054,-0.004] (12 clusters). Half-years flip (20d: 2024H2 -0.132, 2025H1 +0.132) -> intraday 10-20d
  is inconclusive (~2.7 y), leaning negative, never positive.
- Data span: scored intraday decisions run 2024-02-20 .. 2026-10-22 (warm-up windows), not 2023-10 (that is the OHLCV
  start). n = 117,546 is total scored rows; 1b IC uses 117,539.

## Verdict (verify, statistics lens): WEAKENED
Reproduced exactly (byte-identical outputs; scorer spot check exact). "No usable POSITIVE edge" holds: intraday 1b-1d is
pinned at ~0 (+/-0.025) under every spec, the cross-section is ~0 everywhere it matters, and no cell survives BH even
with finer p-values. But "no predictive power at any horizon / flat ~0 with no peak" is overstated: on 10y daily bars the
composite is weakly but STABLY ANTI-predictive at 10-20 days (pooled IC about -0.02 to -0.04; 18/21 half-years negative at
20d; CI excludes 0 with quarterly blocks / all-grid data; robust to dropping any year), entirely through the market-timing
component (group-average score vs group return, IC about -0.10 to -0.12 at 5-10d; EU 20d -0.26). The intraday 20d
headline is phase-dependent (S1 phase = least negative of 30 offset configurations; EU m=15 cycles twice, so these are not
30 independent phases). Caveat: these alternative specs were chosen after seeing S1's results and are not independent of
each other; magnitude is small; whether a contrarian timing overlay survives costs is untested here.
Refinements (after advisor review):
- The strongest phase-free evidence is daily 10d (m=1, one phase): IC -0.023, 17/21 half-years negative (sign p 0.007),
  quarterly-block CI [-0.043,-0.004], year-jackknife [-0.029,-0.017]. At 20d the 18/21 count and S1's -0.044 come from
  offset 0, the more negative of the two phases (offset 1: -0.013); the phase-averaged all-grid value is -0.031
  [-0.055,-0.009] (quarterly blocks).
- Scope (S1 daily_ic.csv, composite): 20d EU -0.068, emerging -0.175, CFD -0.081, futures -0.033, Asia -0.023, US +0.004;
  10d EU -0.031, emerging -0.100, CFD -0.041, US -0.021, Asia 0.000, futures +0.007. Not a global property: US ~0 at 20d.
- Timing decomposition: effective sample = ~120 months / ~40 quarters (CIs blocked by period), not the 1,000+ (grp,key)
  units; post-hoc -> a lead for the longer-holding / contrarian branch, not a validated signal.

Repo check: `git -C "<repo>" status --porcelain` -> 0 lines, exit 0 (clean).
