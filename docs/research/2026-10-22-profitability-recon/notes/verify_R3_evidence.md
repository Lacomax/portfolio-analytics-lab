# verify_R3_evidence — adversarial check of R3 track-record claim (lens: data-integrity)

Claim under test: paper trading cannot prove edge / beat SPY; MinTRL 5.5y@SR0.7, 10.8y@0.5, 30y@0.3;
SR>SPY needs ~95y @SR0.7 rho0.3; 12m gate passes 30-33% of zero-edge and 54-56% of SR0.7;
=> Feb-2026 CPCV OOS Sharpes 0.05-0.30 statistically uninformative.

## Step 1 — re-run (DONE)
- Copied work/R3_evidence/track_record.py -> work/verify/R3_evidence/track_record.py (md5 f1c151ca87154535c45d5c3462943d40 both).
- Ran: "C:/Users/user/anaconda3/envs/tradebot/python.exe" -I track_record.py --paths 20000 --seed 11  (75 s)
- Result: stdout identical to original (48 lines, excluding the 'saved <path>' line); track_record_gate.csv byte-identical (diff empty).

## Step 2 — what the CPCV "Sharpe" actually is (code + artifacts)
- backtests/cpcv_multi_portfolio.py L483-487 (standard mode): path_sharpe = mean_r/std_r of pooled PER-TRADE returns (no sqrt(N), no annualisation).
- L1114-1122 (staged mode, _staged_fold_worker): sharpe = mean(t.pnl_pct/100)/std(...) PER TRADE. Same code at commit 1275910 (last commit on 2026-02-22).
- docs/CHANGELOG.md v3.48.8 (2026-02-11): "Sharpe annualization amplified per-fold noise by up to 15.87x (sqrt(252)) — removed, now raw mean/std".
- => the 0.05-0.30 figures are per-trade Sharpe ratios, NOT annualised. Comparing them to annual-SR thresholds 0.3/0.5/0.7 is a unit mismatch.
- Staged mode (run_staged_cpcv L1129-1344): every combo simulated on all 5 calendar folds, best picked by mean fold Sharpe -> no train/test split; reported best_sharpe is an in-sample max over the grid.
- Standard mode "OOS Sharpe" in comparison report = best (max) non-overfit combo sorted by OOS Sharpe over grids of 5,184-15,552 combos -> selection on the test metric.
- DATA_MONTHS = 12 (L103) -> whole CPCV spans ~12 months (start = now - 370 days).
- Provenance: the 0.301/0.253/0.241/0.087/0.053 figures exist only in Claude auto-memory (memory/project_research_results.md, MEMORY.md); no *_staged_*.json in data/cpcv_results. The only Feb-22 artifact (data/cpcv_results/comparison_2026-02-22.md, standard mode, 91 symbols) shows CON -0.035, SMART 0.086, CARVER -0.070, HYBRID -0.033, MAX 0.255 (status OK, not ROBUST); trades 8624/3566/11956/7909/1311; bootstrap CI flagged SMART and MAX "Significant? YES".
- Internal inconsistency in that report: CON Sharpe -0.035 but PF 1.16 and +$15,779 net; HYBRID -0.033 but PF 1.08 and +$8,494 -> Sharpe input (pnl_pct) and $PnL disagree in sign.

## Step 3 — provenance check
- No *_staged_*.json anywhere in repo (data/cpcv_results, data_post_cutover_backup_20260427T0741/cpcv_results, data_pre_v4db_backup_/cpcv_results all contain only comparison_2026-02-14/15/22/27.md).
- Staged mode computes no overfit %, consistency or ROBUST label -> "all 5 ROBUST, CARVER 28% overfit" cannot come from a staged run. The Feb-22 standard report says CARVER 89% overfit, CON 31%, HYBRID 37%, MAX status OK.

## Step 4 — alternative specifications (work/verify/R3_evidence/verify_alt.py)
Command: "C:/Users/user/anaconda3/envs/tradebot/python.exe" -I verify_alt.py --paths 20000 --seed 2026  (16 s; stdout verify_alt_stdout.txt)
- Analytic A1 matches (30.1/10.8/5.5 y). MinTRL = ~50% power: MC rejection rate at 1393 days, true SR 0.7 = 0.501. 80% power needs 2.28x longer (12.6 y at SR 0.7, 24.7 y at 0.5, 68.7 y at 0.3) -> headline is conservative.
- A2 Memmel matches (94.8 y at SR 0.7, rho 0.3). Alternative 'beat SPY risk-adjusted' = alpha>0 (appraisal ratio (SR_s - rho*SR_m)/sqrt(1-rho^2) = 0.58) needs 8.1 y -> 95 y is the harshest definition; both impractical for paper.
- Gate 12m rho 0.3 analytic: P = Phi(dSR/sqrt(1.4)) = 0.336 (SR0) / 0.567 (SR0.7) vs MC 0.335/0.566.
- Gate MC seed 2026: baseline zero-edge 0.325 (6%) / 0.301 (8%); SR0.7 0.562 / 0.533. t(4) innovations: 0.327/0.303 and 0.561/0.538 (no change). SPY SR 0.4: 0.361/0.328 and 0.596/0.563. rf=0: 0.324/0.282 and 0.557/0.527. SE 0.0035. Ranges hold (zero-edge 28-36%, SR0.7 53-60%).
- Per-trade CPCV (Feb-22 report) naive iid t = s*sqrt(N): CON -3.25, SMART +5.14, CARVER -7.65, HYBRID -2.93, MAX +9.23 -> in their own units these were NOT 'uninformative' by the claim's metric; the reasons they carry no evidence are selection (max over 5k-15k combos ranked on the test metric; staged mode no holdout), non-independent trades (shared scanner, ~12-month window), and a 5-value bootstrap CI.

## Verdict: WEAKENED
Parts A1/A2/B reproduce byte-for-byte and are analytically correct (if anything conservative: 50% power). The last sentence's reasoning is a unit mismatch (per-trade vs annualised SR) and its premise has weak provenance; the conclusion 'CPCV was uninformative' survives only on different grounds.
