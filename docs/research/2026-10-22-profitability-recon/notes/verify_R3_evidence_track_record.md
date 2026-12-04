# verify_R3_evidence — track-record / paper-gate claim (statistics lens)

Status: COMPLETE. VERDICT: WEAKENED (reran=true). Verifier working dir:
C:/Users/user/AppData/Local/Temp/claude/C--Users-user-OneDrive-Dokumente-13-Claude-ai-Personal-Tradebot/20ca5cfc-99be-4486-b6ab-7a3076fe9f95/scratchpad/recon/work/verify/R3_evidence/stats_lens/
(private subfolder: another verifier is also writing into verify/R3_evidence/.)

## Claim under test
Paper trading cannot prove an edge / beating SPY. MinTRL 5.5y @SR0.7, 10.8y @0.5, 30y @0.3; SR>SPY needs ~95y @SR0.7 rho0.3;
12m gate passes 30-33% zero-edge and 54-56% SR0.7; therefore Feb-2026 CPCV OOS Sharpes 0.05-0.30 statistically uninformative.

## Step 1 — exact re-run (DONE)
Command: "C:/Users/user/anaconda3/envs/tradebot/python.exe" -I track_record.py --paths 20000 --seed 11
(copy of work/R3_evidence/track_record.py in stats_lens/). Runtime 76 s.
Result: stdout and track_record_gate.csv byte-identical to the originals (diff empty, except the "saved" path line).

## Step 2 — what the CPCV "OOS Sharpe" actually is (code read, DONE)
- backtests/cpcv_parameter_optimizer.py:1221-1226 compute_fold_metrics: "Per-trade Sharpe (NO annualization — CPCV folds are
  not time periods)": mean(net pnl_pct per trade)/std, ddof=1.
- backtests/cpcv_multi_portfolio.py:455-529: per path, trades pooled across ALL symbols (sufficient stats), path Sharpe = per-trade
  mean/std; result.oos_sharpe = mean of the 5 path Sharpes.
- cpcv_parameter_optimizer.py:2642-2648 get_cpcv_paths: C(N,1)=5 paths, i.e. plain 5-fold CV with purge/embargo, not C(N,k>=2).
- docs/CHANGELOG.md v3.48.8 (2026-02-11): annualization by sqrt(252) explicitly REMOVED ("now raw mean/std").
- data/cpcv_results/comparison_2026-02-22.md (91 symbols, 12 months): OOS trades 1,311 (MAX) to 11,956 (CARVER); grid 5,184-15,552
  combos per portfolio; best combo picked by OOS Sharpe (sorted by oos_sharpe). Report's own "bootstrap CI" resamples 5 path values.
- The 0.30/0.25/0.24/0.09/0.05 numbers (ROADMAP.md:313, MEMORY) are from the staged 452-symbol run; its per-portfolio trade counts
  are not saved in repo (only comparison_2026-02-22.md for the 91-symbol run, 02-27 CON-only).
=> The claim's last sentence applies an ANNUALISED-Sharpe yardstick to a PER-TRADE Sharpe. Units mismatch.
- R3_evidence.md:355-357 states the inference explicitly: "a true Sharpe of 0.3 needs ~30 years of daily data to reject zero ...
  Live losses do not contradict the CPCV numbers — those numbers were indistinguishable from zero." -> annualised yardstick applied
  to a per-trade statistic.

## Step 3 — MC stability (DONE)
Original script, seed 2026 (stats_lens/seed2026/stdout_seed2026.txt): 12m vol6% rho0.3 SR0 0.335 (orig 0.330), SR0.7 0.563 (0.563);
vol8%: 0.300 (0.303), 0.535 (0.542); 36m vol6%: 0.187 (0.193), 0.563 (0.566). Within ~2 MC SE.

## Step 4 — sensitivity.py (DONE): stats_lens/sensitivity.py --paths 20000 --seed 7 -> sensitivity_stdout.txt, s4_gate_specs.csv, s5_multiple_testing.csv (54 s)
S1 MinTRL (yrs, SR 0.7): claim 5.5 = exactly 50% power (S6 exact check: P(reject)=0.500); 80% power 12.6; Bonferroni-5 11.1 (20.5 @80%);
   AR(1) +0.2 8.3 / -0.2 3.7 (naive-annualised SR); exkurt10 skew-1 5.8; monthly sampling 5.7 (frequency is not doing the work).
   Smallest SR detectable in 1y: 1.64 (50% power) / 2.49 (80%); in 3y: 0.95 / 1.44. Power at 1y for SR 0.7 = 17%.
S2 beat SPY (SR_s 0.7, rho 0.3, SPY SR 0.5): Memmel two-sample 94.8y (claim, reproduced) | one-sample vs known SPY SR 67.7y |
   alpha/appraisal-ratio test (IR 0.58) 8.1y. SPY SR 0.4 -> 42y, 0.6 -> 379y. SPY long-run excess SR 1993-2026 (rf 2% const) 0.54.
S3 gate (Sharpe part) conditional on SPY realised 12m SR s (zero edge): s=-1.5 0.83, -1 0.72, 0 0.44, 0.5 0.30, 1 0.19, 2 0.05, 2.5 0.02.
   SPY rolling-252d excess SR 1993-2026: median 0.83, 5-95% -0.82..2.26. E[pass] zero-edge: N(0.5,1) model 0.336 vs historical 0.27;
   SR0.7: 0.567 vs 0.49. CPCV window (SPY SR 0.68) zero-edge 0.255; last 12m (SPY SR 1.11) 0.166.
S4 12m gate MC (zero-edge / SR0.7), vol 6%: normal 0.328/0.561; mv-t4 0.329/0.567; GARCH 0.324/0.554; AR+0.2 0.336/0.552; AR-0.2 0.321/0.577;
   SPY SR0.3 0.389/0.623; SPY SR0.8 0.250/0.467; historical SPY windows 0.251/0.464. Higher vol (normal): 12% 0.190/0.391, 15% 0.104/0.253,
   20% 0.028/0.088, 30% 0.001/0.004. Likelihood ratio P(pass|0.7)/P(pass|0) = 1.6-2.4 for vol<=15% (posterior from 20% prior -> 0.29-0.38).
S5 5 zero-edge portfolios, 12m, vol 6%: P(>=1 passes) 0.72 (c=0.15), 0.68 (0.3), 0.61 (0.5), 0.51 (0.8). Live pairwise corr -0.20..0.72.
S7 CPCV 91-sym run: naive t MAX 9.23, SMART 5.14, CON -3.25, CARVER -7.65, HYBRID -2.93. Path dispersion (5 paths): MAX design effect 5.8,
   t over paths 3.84 (df 4); SMART deff 2.7, t 3.13. Worst-case selection deflation (8,748 iid trials, n_eff 226 from deff) gives null
   E[max] ~0.254 ~= MAX 0.255 -> borderline; with N_eff trials 100 -> 0.167 (MAX above). Labels: 3 of 5 "ROBUST" have NEGATIVE OOS SR;
   CON SR -0.035 with +$15,779 PnL, MAX path0 -$259 with SR +0.19 -> per-trade % metric not an equity-curve Sharpe.
S8 live paper 2026-04-28..05-27 (21 weekday returns): ann vol 19-40% (EW5 16%) vs 6-8% assumed in the gate MC; ann SR -4.4..-10.8,
   95% CI excludes 0 for CON, HYBRID, EW5; SPY +4.9% in the same window.

## Step 5 — live per-trade Sharpe vs CPCV per-trade Sharpe (DONE): stats_lens/live_per_trade.py --boot 4000 --seed 5 -> live_per_trade_stdout.txt/.csv
Same metric (mean/std of per-trade net return on notional), entry-day cluster bootstrap:
  MAX  full-close -0.604 (CI -0.77..-0.48), +partials -0.456 (-0.61..-0.30) vs CPCV +0.255 (91-sym) / +0.30 (staged): z -9 to -12 (live SE only;
       ~-7 adding CPCV between-path SE 0.067 in quadrature).
  HYBRID -0.371 / -0.113 vs staged +0.24: z -7.3 / -3.8.  SMART -0.195 / -0.037 vs staged +0.25: z -5.0 / -3.4.
  CON -0.118 vs +0.09: z -1.9.  CARVER -0.064 / +0.078 vs +0.05: z -1.3 / +0.3.
=> The CPCV numbers were NOT "indistinguishable from zero" in their own units, and live DOES contradict them for MAX/HYBRID/SMART:
   that gap is a backtest-vs-live signal (selection, fidelity, regime), not sampling noise.

## Step 6 — robustness of the S7/Step-5 numbers (DONE): stats_lens/deff_ci.py -> deff_ci_stdout.txt
- Path design effect is a 5-point (df 4) estimate: MAX deff 5.8, 95% CI 2.1..48.1 -> total n_eff 27..627; worst-case selection-null E[max]
  (8,748 iid trials) 0.73..0.15 vs observed 0.256 => after selection, MAX's CPCV number is UNDETERMINED (could be noise or real).
  SMART deff 2.7 (1.0..22.3), n_eff 160..3,685, E[max] 0.30..0.06 vs 0.086.
- Conservative live-vs-CPCV z (CPCV between-path SE 0.067 added in quadrature, vs the 91-sym 0.255): MAX -8.6 (full close), -6.9 (+partials);
  SMART -3.0 / -1.4. Selection bias alone predicts live decay vs a selected max, so the gap cannot separate selection vs fidelity vs regime;
  it only shows the gap is signal, not sampling noise.

## Final verdict: WEAKENED
- Reproduced exactly: A1 (5.5/10.8/30.1 y), A2 (94.8 y), B (12m zero-edge 0.330/0.303, SR0.7 0.563/0.542). Seed 2026 within MC error.
- Robust: a 12-36m paper window cannot statistically confirm a modest (SR<=1) edge or SPY outperformance; gate LR only 1.6-2.4.
- Overstated/fragile: (1) "cannot prove an edge" is not universal (SR>=1.5 detectable in ~1y; high-turnover trade-level evidence accumulates fast);
  MinTRL numbers are 50%-power (80% power ~2.3x longer). (2) 95y is specific to the two-sample Sharpe-difference test (alpha test ~8y).
  (3) Gate pass rates are spec-dependent: zero-edge 0.25 (historical SPY) to 0.39 (SPY SR 0.3); conditional on the SPY year 0.02..0.83;
  at the live bot's 19-40% vol the DD<10% leg fails ~everything; 5 shared-scanner portfolios -> P(>=1 zero-edge passes) 0.51-0.72.
  (4) CPCV sentence: units error (per-trade, non-annualised SR judged with an annualised MinTRL); in its own units the CPCV numbers were
  distinguishable from zero (naive t MAX 9.2, path t 3.8) and live per-trade SR sits 7-9 SE below MAX's CPCV value. "Should not have been
  trusted as live-edge evidence" survives on OTHER grounds: selection over 5k-15k grid combos with the OOS metric, one 12-month regime,
  per-trade % metric inconsistent with dollar PnL, negative-OOS portfolios labelled ROBUST, only C(5,1)=5 paths.
- Caveats: staged 452-sym numbers (0.30/0.25/0.24/0.09/0.05) have no saved artifact (91-sym run used as proxy); CPCV used 1h US bars vs 5m live;
  partial legs gross-only; gate MC at 6-8% vol is fine for a vol-targeted successor but not for the current bot.
- git -C <repo> status --porcelain: EMPTY (clean) at end of run.
