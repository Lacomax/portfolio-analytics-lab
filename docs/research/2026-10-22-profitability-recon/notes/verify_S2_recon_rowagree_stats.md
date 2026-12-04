# verify S2_recon — row-level live vs completed-bar agreement (statistics lens) — FINAL

Claim under test (S2_recon, sections A/B): across all logged 1h/4h signal rows, live score vs completed-bar score:
Pearson 0.978 [0.974, 0.981], sign agreement 96.0%, |gap| >= 15 on 7.6% [6.5, 8.7]; live-eligible(45) not
completed-eligible 7.1% [5.6, 8.9]; completed-eligible not live 8.9%. Best on EU 4h, worst on futures, Asian 1h, EM 1h.
686,267 rows, 229 symbols, 28 days; day-cluster bootstrap. Stratified 20K sample: corr 0.968, flips 9.2% [7.9, 10.7].

Work dir: C:/Users/user/AppData/Local/Temp/claude/C--Users-user-OneDrive-Dokumente-13-Claude-ai-Personal-Tradebot/20ca5cfc-99be-4486-b6ab-7a3076fe9f95/scratchpad/recon/work/verify/S2_recon/stats_rowagree/
Python: "C:/Users/user/anaconda3/envs/tradebot/python.exe"

## Log
1. Copied s2_analyze.py -> stats_rowagree/s2_analyze_orig.py (pristine) and s2_analyze.py (only change: input dir
   from argv, output dir = stats_rowagree/out). Original rows.parquet md5 a10f40f33d3a6d637bbdf3281ab2e082 (22:25).
   An independent replay re-run by another verifier (verify/S2_recon/out/rows.parquet, 23:04, same log counts:
   686,267 rows, 14,695 runs, 551 trades, 17,095 scorer calls) is used for a determinism check only.
2. RE-RUN (exact): `cd stats_rowagree; "C:/Users/user/anaconda3/envs/tradebot/python.exe" -I s2_analyze.py <S2_recon/out> <stats_rowagree/out> > out/analyze.txt`
   -> out/analyze.txt is byte-identical to S2_recon/out/analyze.txt (whole file, sections A-G). Headline numbers reproduce:
   Pearson 0.977731 [day 0.974,0.981], sign 0.960059, |gap|>=15 0.075635 [0.065,0.087], live-not-comp45 0.071255
   [0.056,0.089], comp-not-live45 0.08884; EU 0.9943/2.06%/2.65%; FUT 0.9696/11.3%/10.1%; ASIA 0.9422/17.9%/11.7%;
   EM 0.9540/18.4%/12.1%; CFD 0.9144/2.3%/never eligible.
   Same script on the INDEPENDENT replay output (verify/S2_recon/out, another verifier's re-run of s2_replay.py):
   section A (lines 1-74) identical => full-population numbers are deterministic. Section B (stratified sample) differs
   slightly (corr 0.96845->0.96848, flips 9.15%->8.98%, ge15 10.91%->10.89%): rows.parquet row order depends on worker
   completion order, so 'seed 12345' does not pin the 20K sample across replays (minor reproducibility caveat).
3. Structure (v_explore.py): 686,267 rows = only 24,864 distinct (symbol, run, k) states = (S_live, S_comp) pairs
   (median 17 rows/state, max 1,531: frozen CFD weekend frames); 14,695 runs; 4,624 symbol-days. EU 4h rows only Mon-Fri
   07-17 UTC, ASIA 00-06 UTC, EM 13-20 UTC (market hours); FUT and CFD logged 24/7 incl. weekends: FUT weekend (Sat+Sun)
   rows 68,671 = 19.9% of FUT rows (53% complete_current, 45% frozen partial_completed_since Friday stub).
   FUT weekday vs weekend: |gap|>=15 13.4% vs 3.1%; flips45 9.9% vs 10.5%.
4. v_stats.py (`"C:/Users/user/anaconda3/envs/tradebot/python.exe" -I v_stats.py > out/v_stats.txt`, B=2000, seed
   20261022; grid saved to out/v_stats_grid.csv). Sanity: recomputed gate flags == S2 E45/E40 on all rows.
   a) CI METHOD / EFFECTIVE N (row-weighted = S2 spec), 95% percentile CIs:
      ALL Pearson 0.9777: day [0.9744,0.9809] | symbol [0.9736,0.9815] | two-way day x symbol [0.9715,0.9828]
      ALL |gap|>=15 7.56%: day [6.38,8.62] | symbol [6.46,8.71] | two-way [5.91,9.26]; N_eff ~2,190 (day) / ~994 (2-way) of 686,267 rows
      ALL flipL45 7.13%: day [5.64,8.71] | symbol [5.83,8.54] | two-way [5.09,9.72]; N_eff ~1,090 (day) / ~464 (2-way) of 215,593 live-eligible rows
      ALL flipC45 8.88%: day [7.33,10.49] | two-way [6.66,11.36].  Leave-one-ISO-week-out ranges narrow (flipL45 5.9-8.1%, ge15 7.2-7.8%).
      => two-way (pigeonhole, product weights) CIs are up to ~1.5x wider than the day CIs. The pigeonhole bootstrap is
         conservative (over-counts interaction variance), so the honest interval lies BETWEEN the one-way and two-way
         results; N_eff is a range (~460-2,200 depending on clustering), not 686K. Point estimates stable over time.
   b) SPEC GRID (point [day CI]) ALL classes: Pearson / |gap|>=15 / sign / flipL45 / flipC45
      row, all rows (S2)          0.978 / 7.6 / 96.0 / 7.1 / 8.9
      row, tradable (drop FUT+CFD Fri>=21 UTC..Sun<22 UTC) 0.977 / 8.2 / 95.7 / 6.5 / 9.4
      row, identified frames only 0.978 / 7.1 / 96.3 / 6.7 / 8.4   (ASIA gets WORSE: Pearson 0.913, ge15 21.4%)
      row, tradable & no fresh (<10 min) bar completion 0.978 / 7.8 / 95.9 / 6.3 / 9.0
      run-weighted (each live-score run once) 0.977 / 8.8 [7.7,10.0] / 95.9 / 6.8 / 9.0
      symbol-day weighted         0.981 / 6.8 / 96.8 / 6.0 / 7.3
      STATE-weighted (each distinct (symbol,run,k) = (S_live,S_comp) pair once, 24,864 states)
                                  0.962 [0.957,0.967] / 15.3 [14.1,16.5] / 93.6 / 9.8 [8.6,11.1] / 12.8  <- all OUTSIDE reported CIs
      EU 4h under state weighting: Pearson 0.967, ge15 14.3%, flipL45 8.6% [6.9,10.5] (row: 0.994 / 2.1% / 2.6%).
   c) RANKING (bootstrap share of replicates where A better): row-weighted (S2 spec), day and two-way: EU better than
      FUT/ASIA/EM on every metric with P >= 0.995. EU vs CFD: CFD better on mean |gap| (P(EU better)=0.000-0.003),
      ge15 a toss-up (0.62-0.67); EU better on Pearson (CFD Pearson 0.914 is LOWEST of all classes: range restriction,
      CFD live-score sd 9.7 vs EU 48.9). Among FUT/ASIA/EM: FUT clearly better than ASIA/EM on Pearson/|gap| (P 0.92-1.0)
      but NOT on flips (flipL45 FUT>ASIA 0.71-0.82, FUT>EM 0.66-0.71, ASIA vs EM ~0.5; flipC45 FUT worse than ASIA 0.35-0.41).
      Under STATE weighting EU is not separable from ASIA (P(EU better) 0.57-0.92 by metric, two-way).
   d) Stratified 20K sample: design-weighted (pop/n_sample) -> Pearson 0.9773, ge15 7.43%, sign 96.0%, flipL45 7.01%
      [5.44,8.77], flipC45 9.31% == population. The reported unweighted 0.968 / 9.2% are equal-allocation artifacts, not
      an independent corroboration or a population estimate.
   e) Concentration: leave-one-symbol-out class flipL45 ranges tight (EU 2.54-2.69%, FUT 9.57-10.35%, ASIA 11.25-12.25%,
      EM 10.99-12.79% with only 3 symbols). Threshold sensitivity: |gap|>=10 14.4%, >=20 4.4%; flipL40 6.6%, flipL50 7.0%.
      Mean bias S_live - S_comp = -0.19 pts (CCC == Pearson to 3 dp).
5. v_stats2.py (`"C:/Users/user/anaconda3/envs/tradebot/python.exe" -I v_stats2.py > out/v_stats2.txt`, B=2000, seed 777):
   a) Why state weighting differs: 35.6% of EU states (4,060/11,411) are 'k-transition' states = a 4h bar completed
      while the live score (run) was unchanged (median 1 row, 2.9% of EU rows; frames complete_stale 52% /
      partial_completed_since 47%): ge15 35% and flipL45 18% (state-weighted). Time weighting gives them 2.9%, state
      weighting 35.6%. They do not create new live-entry triggers (live eligibility unchanged within a run), so state
      weighting over-weights them; run-start weighting is the decision-moment spec.
   b) RUN-START spec (first row of each of 14,695 live-score runs = moments the live score changed):
      ALL Pearson 0.975 [2w 0.969,0.980], ge15 9.6% [day 8.3,10.9; 2w 7.9,11.4] (outside reported [6.5,8.7]),
      sign 95.6%, flipL45 7.5% [day 6.5,8.4; 2w 6.0,9.1] (inside), flipC45 9.2%. EU 2.9% / 3.6%; FUT 16.2% / 11.9%;
      ASIA 18.8% / 12.7%; EM 19.9% / 15.3% => EU still best vs FUT/ASIA/EM.
   c) Signed near-gate Pearson (live score +35..+65 / -65..-35, row-weighted, no CFD): 0.65 / 0.59 (EU 0.80/0.85,
      FUT 0.60/0.49, ASIA 0.39/0.51, EM 0.60/0.44); flipL45 in band 11.9% / 13.9% (ASIA 21-26%). Pearson 0.978 is a
      full-range (+-100) number and does not describe agreement where the gate decides.
   d) Moving-block day bootstrap (blocks 1/3/5/7 days, circular): CIs ~= day-cluster CIs (flipL45 [5.2-5.7, 8.7-8.9])
      => little serial correlation across days; the CI shortfall is the missing symbol dimension (two-way), not time.
   e) Multiple testing: EU better than FUT/ASIA (all metrics) P=1.000 in 2,000 two-way replicates; EU vs EM on
      sign/flipL45/flipC45 P=0.997/0.995/0.998 (two-way) = borderline after Bonferroni over 21 comparisons (EM = 3 symbols).

## Verdict: WEAKENED (numbers reproduce exactly; precision and ranking wording overstated)
- Reproduced byte-for-byte (sections A-G) and deterministic across an independent replay (section A).
- Robust: flipL45 (decision metric) 5.9-7.5% across row / run / run-start / symbol-day / tradable / identified specs;
  Pearson 0.975-0.981; sign 95.6-96.8%; time-stable (leave-one-week-out flips 5.9-8.1%).
- Overstated: (1) day-cluster CIs ignore the symbol dimension; joint day x symbol clustering widens them by up to
  ~1.5x (flips [5.1,9.7] vs [5.6,8.9]; ge15 [5.9,9.3] vs [6.5,8.7]; conservative upper bound on width); N_eff is
  ~460-2,200 depending on clustering, not 686K. (2) |gap|>=15 is spec-sensitive: 6.8-9.6% across reasonable
  specs (9.6% [8.3,10.9] at live-score changes, outside the reported CI); 15.3% if each distinct (S_live,S_comp)
  pair counts once = sensitivity bound driven by 1-row bar-completion states (S2's own EU entry result, 2/337 = 0.6%
  not qualifying, fits row/run weighting (EU 2.6-3.6%) rather than state weighting (8.6%)). (3) 'Best on EU 4h, worst on futures/Asia/EM' holds
  for flips and |gap| vs FUT/ASIA/EM, but by the claim's own Pearson CFD (0.914) is the worst class and by mean |gap|
  CFD (1.17) beats EU (1.90); no ordering among FUT/ASIA/EM on flips (P 0.5-0.82); under state weighting EU ~ ASIA.
  (4) 'agree closely' rests on a range-driven Pearson: within the decision band it is 0.59-0.65 and 12-14% of
  live-eligible rows flip. (5) The stratified-sample numbers (0.968, 9.2%) are equal-allocation artifacts:
  design-weighted they return the population values (0.977, 7.0%); not corroboration; seed does not pin the sample
  across replays (row order).

## Reproduce (cwd = work/verify/S2_recon/stats_rowagree; tradebot python; all READ-ONLY)
- s2_analyze.py <RECON>/work/S2_recon/out <RECON>/work/verify/S2_recon/stats_rowagree/out > out/analyze.txt  (byte-identical to S2)
- s2_analyze.py <RECON>/work/verify/S2_recon/out <...>/stats_rowagree/out_rerun > out_rerun/analyze.txt  (other verifier's replay; section A identical)
- v_explore.py (structure); v_stats.py > out/v_stats.txt (B=2000, seed 20261022; out/v_stats_grid.csv); v_stats2.py > out/v_stats2.txt (seed 777)
- git -C <repo> status --porcelain: empty.
