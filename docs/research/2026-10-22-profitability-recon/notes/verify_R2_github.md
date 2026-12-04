# Verify R2_github — CPCV validation layer cannot detect overfitting

Work dir: C:/Users/user/AppData/Local/Temp/claude/C--Users-user-OneDrive-Dokumente-13-Claude-ai-Personal-Tradebot/20ca5cfc-99be-4486-b6ab-7a3076fe9f95/scratchpad/recon/work/verify/R2_github/
(copies of backtests/cpcv_parameter_optimizer.py, cpcv_multi_portfolio.py, cpcv_portfolio_grids.py, cpcv_entry_precompute.py and data/cpcv_results/*.md taken before any run)

## Code re-read (verified)
- cpcv_parameter_optimizer.py:189 N_FOLDS=5; :2642-2648 get_cpcv_paths = 5 leave-one-fold-out splits (k=1). In Lopez de Prado terms phi[N=5,k=1] = k/N*C(N,k) = 1 backtest path (5 splits), so it is plain purged K-fold.
- apply_purge_embargo: purge/embargo only trims TRAIN; test = full fold. Each bar is OOS exactly once and IS 4 times.
- cpcv_multi_portfolio.py:483-487 pooled per-trade mean/std of pnl_pct across symbols; compute_fold_metrics comment "Per-trade Sharpe (NO annualization)". oos_sharpe = mean of 5 fold Sharpes.
- ParamResult.consistency = share of folds with net_pnl>0 (dollar); ROBUST = not is_overfit and consistency>=0.6 (:789-797).
- Selection: sorted by oos_sharpe desc, first with not is_overfit and >=5 trades (:777-787) -> argmax among non-flagged.
- pnl and pnl_pct are BOTH net of commission (cpcv_parameter_optimizer.py:1826-1845, 2535-2554): net = gross - entry_comm - exit_comm; pnl_pct = net/notional*100. So the Sharpe/PnL sign mismatch is size weighting (unweighted % vs USD-weighted), not gross-vs-net.
- grep -rniE 'deflated|pbo|cscv|haircut' --include=*.py src backtests cli scripts tests -> 4 hits, all false positives ("Dropbox" contains "pbo"); no DSR/PBO/CSCV code.
- STAGED mode (run_staged_cpcv, cpcv_multi_portfolio.py:1129-1345), which per CHANGELOG v3.80.0 produced the 9 params applied 2026-02-22 (513 min, 452 symbols): no train/test at all (evaluates every combo on all 5 calendar folds, averages Sharpe, argmax, coordinate descent per market, prune after 2 folds). Never calls get_cpcv_paths, no IS/OOS, no ROBUST label. Writes {pf}_staged_{date}.json (none on disk).
- indicator_optimizer.py has --cv holdout mode (train folds 0..K-2, test fold K-1) = genuine single holdout; --cv-full mode selects on averaged OOS (same flaw). Forex 7.81x "OVERFIT" came from --cv-full.
- Background figures (MAX 0.301, SMART 0.253, HYBRID 0.241, CON 0.087, CARVER 0.053) only in auto-memory MEMORY.md; not in any of the 4 on-disk comparison reports nor CHANGELOG.

## Grid sizes (re-run)
- work/verify/R2_github/grid_sizes.py -> standard full grids now: CON 5184, SMART 15552, CARVER 11664, HYBRID 8748, MAX 8748 (MAX was 39366 in 02-14/02-15 reports).
- work/verify/R2_github/staged_sizes.py -> STAGED mode per portfolio: us_stock 162, european 108, futures 108, forex 72, cfd 108, leveraged 36, global 108 = 702 combos (coordinate descent, no holdout).

## External (license) check
- api.github.com/repos/esvhd/pypbo -> AGPL-3.0 (confirmed).
- eslazarev/purged-cross-validation -> MIT; description lists CPCV + deflated Sharpe; PBO/CSCV not mentioned in metadata.

## Empirical harness (work/verify/R2_github/null_selection.py)
Drives the REAL cmp.run_portfolio_cpcv() + cmp.generate_comparison_report() (monkeypatched get_grid, _simulate_fold_worker,
ProcessPoolExecutor->ThreadPoolExecutor, RESULTS_DIR->scratch). Synthetic sufficient stats: 40 symbols x 5 folds, ~40 candidate
trades per (symbol,fold), grid 1,536 combos (8 min_score x 6 exit scales x 32 exit-noise variants). Spec B = correlated grid
(shared trade pool, subset by score, scaled exits + 0.35 sigma exit noise); spec A = iid trades per combo. IS for path p = union
of other 4 folds (approximation of the real re-simulation; purge/embargo ignored). Replica of OOS Sharpe formula == code output
(replica_matches_code=True every world).
Smoke (1 world): corr(IS,OOS) across grid = 0.998-0.9997 in every scenario; selected IS/OOS ratio 0.99-1.01.

## Fix-feasibility checks
- Standard-mode Trade objects carry no entry_time/exit_time (grep 'entry_time=' in cpcv_parameter_optimizer.py -> 0 hits; Trade has them as Optional in src/core/types.py:349-350), and _simulate_fold_worker reduces each (symbol,fold) to 11 sufficient stats -> no daily portfolio return series exists; per-symbol independent simulation (cpcv_parameter_optimizer.py:149-154 NOTE). "Daily annualised Sharpe vs SPY" therefore needs simulator + worker changes (or the staged/unified engine), not a ~drop-in.
- Deletable lines: get_cpcv_paths 7; multi IS/OOS heuristic 545-575 = 31; single-portfolio optimizer duplicates ~23 (2775-2797) + ~16 (2930-2945); _bootstrap_sharpe_ci ~32. Nested selection NEEDS the IS pooling (510-528, keep). So ~70-110 deletable vs ~100 added: net-negative not established; new-feature PRs are exempt anyway (CONTRIBUTING.md:135-139).
- The fix as scoped (replace get_cpcv_paths + IS/OOS heuristic) does not touch run_staged_cpcv, the path that set the production params on 2026-02-22 (CHANGELOG v3.80.0).

## 20-world run (in progress; log work/verify/R2_github/run20.log)
- B_null_nofee (zero edge, no fees, correlated grid): 18/20 ROBUST, 2/20 OK, 0 OVERFIT; selected "OOS Sharpe" always > 0 (+0.003..+0.074).
- B_null_fee (zero gross edge + IB-like min-commission fees): 14 WEAK, 5 OK, 1 ROBUST (w4: ROBUST with OOS Sharpe -0.051 -> reproduces the 02-22 "ROBUST with negative Sharpe" pattern from dollar-weighted consistency vs unweighted %-Sharpe).

## Report sign check (work/verify/R2_github/sign_mismatch.py on the copied reports)
- 02-22: 11/25 fold cells have dollar PnL and per-trade Sharpe of opposite sign (+2 cells with Sharpe 0.00). CON 0/5 Sharpe>0 but 4/5 PnL>0; HYBRID 0/5 vs 3/5; CARVER 0/5 vs 3/5; MAX 5/5 Sharpe>0 but 2/5 PnL>0 (labelled OK). 02-27 CON: 3/5 mismatched, ROBUST at -0.049.
- Same 02-22 report's own bootstrap CI section marks CON/CARVER/HYBRID "Significant? NO" with CIs wholly below 0 -> the report contradicts its own ROBUST label.

## DSR hurdle note (python -c with scipy, Bailey-LdP expected-max formula)
- E[max SR]/sd(trial SRs): N=50 -> 2.28, 702 -> 3.15, 5184 -> 3.70, 15552 -> 3.97, 39366 -> 4.18. With a highly correlated grid, N_trials = raw grid size over-deflates (hurdle ~1.6-1.8x the N_eff~50 level); use an effective N (clustering/eigenvalues). Conservative direction, so acceptable for a "no edge" screen, but it costs power.

## 20-world results (work/verify/R2_github/results_20worlds.json; summary_20worlds.txt via summarize.py; bootstrap 95% CI over worlds)
Cmd: cd work/verify/R2_github && PYTHONDONTWRITEBYTECODE=1 <tradebot python> -B null_selection.py 20 results_20worlds.json ; <python> -B summarize.py results_20worlds.json
| scenario | labels (real report code) | selected "OOS Sharpe" | same combo on fresh world | selection bias | nested (pick on IS) | sel flagged | IS/OOS median | PBO (10 worlds) |
|---|---|---|---|---|---|---|---|---|
| B null, no fee (correlated grid) | 18 ROBUST, 2 OK | +0.030 [+0.023,+0.038], 20/20 >0 | +0.008 [-0.002,+0.018] | +0.022 [+0.011,+0.035] | -0.007 [-0.017,+0.004] | 0/20 | 0.998 | 0.59 |
| B null + fees | 15 WEAK, 4 OK, 1 ROBUST (at -0.051) | -0.066 | -0.091 | +0.025 [+0.011,+0.040] | -0.088 | 0/20 | 0.995 | 0.10 |
| A null, no fee (iid combos) | 20 ROBUST | +0.078 [+0.073,+0.082] | -0.003 [-0.014,+0.007] | +0.081 [+0.070,+0.092] | +0.025 [+0.009,+0.042]* | 0/20 | 0.999 | 0.45 |
| B real edge (+0.30% on score>=60) | 20 ROBUST | +0.174 | +0.144 | +0.030 | +0.143 | 0/20 | 0.997 | 0.05 |
corr(IS,OOS) across the 1,536-combo grid >= 0.983 in every world (>=0.997 outside B-null-nofee): IS and OOS are the same full-sample statistic, so the IS/OOS flag cannot fire on the selected combo.
*nested_check.py: 40 extra spec-A worlds give nested +0.004 (SE 0.0055); cross-world fold-p control +0.003 (SE 0.004) -> the +0.025 was a seed fluke; nested is unbiased.
Takeaways: (1) labels cannot separate a lucky null (18-20/20 ROBUST) from a real edge (20/20 ROBUST); (2) only a fee-dominated null gets WEAK, via negative dollar PnL, not via the overfit check; (3) PBO alone does not flag the fee null (0.10, ranking is stable while every combo loses) -> PBO must be paired with nested-OOS level / DSR.
Limitations: synthetic sufficient stats, IS = union of other folds (real code re-simulates on concatenated train folds; boundary/warm-up effects lower the real IS-OOS correlation, consistent with real reported ratios 0.27-1.35); grid 1,536 not 5,184-39,366; 40 symbols not 91. Bias would grow with grid size.
- Spec-A nested, all 60 worlds (seeds 3000-3059): +0.011 (SE 0.0048) vs code-selected +0.078; cross-world control +0.003 (SE 0.004); E=0 exactly by sign-flip symmetry.
- Framing: harness corr(IS,OOS) is built in by construction (IS = union of other folds); for the real code rely on reports: selected IS/OOS mostly <1 (02-22: 0.55/0.27/0.51/0.51/0.93), and 31%/89%/37% of CON/CARVER/HYBRID grids flagged yet winners ROBUST -> flag = grid pre-filter, vetoes only if 100% flagged.

## Verdict: WEAKENED (diagnosis of standard mode reproduced; scope + fix/effort overstated). git status --porcelain: empty.
