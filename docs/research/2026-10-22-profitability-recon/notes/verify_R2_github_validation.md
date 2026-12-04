# verify_R2_github — adversarial check of "validation layer cannot detect overfitting" (CPCV claim)

Lens: code-reading (trace flags/modes/callers). Repo read-only (HEAD 39e8faf). Scripts: C:/Users/user/AppData/Local/Temp/claude/C--Users-user-OneDrive-Dokumente-13-Claude-ai-Personal-Tradebot/20ca5cfc-99be-4486-b6ab-7a3076fe9f95/scratchpad/recon/work/verify/R2_github/
Status: IN PROGRESS (written incrementally)

## Step 1 — cited lines re-read (HEAD)
- cpcv_parameter_optimizer.py:189 N_FOLDS=5; :2642-2648 get_cpcv_paths -> leave-one-fold-out (5 splits). CONFIRMED.
- Standard mode: params are NOT fitted on train folds anywhere; "IS" = same fixed ParamSet simulated on the 4 train folds
  (evaluate_params_on_symbol :2683-2729, precompute_all :2843-2870). So IS/OOS ratio compares one fixed rule on 4/5 vs 1/5
  of the data = fold heterogeneity, not selection-induced overfit.
- cpcv_multi_portfolio.py:483-487 pooled per-trade mean/std per path, :525 mean over paths, no annualisation. CONFIRMED.
- :536-540 fold_results built from path $ PnL -> consistency (cpcv_parameter_optimizer.py:625-631, f.net_pnl > 0). CONFIRMED.
- :777-797 winner = first combo (sorted by OOS Sharpe desc) not is_overfit and >=5 OOS trades; ROBUST = not overfit & consistency>=0.6.
- Both-negative quadrant (:553-558): OOS<0 & IS<0 -> overfit only if |IS/OOS| < 0.5. A negative-OOS combo is therefore eligible.

## Step 2 — other code paths that could make the claim false
- Code at the commit preceding the 02-22 report (d3c583d, 2026-02-21 23:19 +0100; extracted to work/verify/R2_github/{cmp,opt}_d3c583d.py):
  same get_cpcv_paths (C(N,1)), same consistency (net_pnl>0), same pooled per-trade Sharpe, same ROBUST rule. -> the 02-22 labels came from this logic.
- grep -rniE "deflat|pbo|cscv|haircut|probabilistic.sharpe|psr|reality.check|bonferroni|false.discovery|multiple.test|mintrl|bailey"
  over *.py/*.md/*.yaml (excl. claude-web/_Legacy): 0 code hits. CONFIRMED "no DSR/PBO".
- config.yaml:1044-1052 `backtest.walk_forward` (enabled:false, max_overfitting_pct 20) is DEAD config: only src/config/* parse it;
  no consumer in src/backtests/cli/scripts (grep ".walk_forward|max_overfitting_pct|train_months" -> 0). Does not rescue the claim.
- STAGED mode (--staged; run_staged_cpcv cpcv_multi_portfolio.py ~1129-1344): does NOT use get_cpcv_paths; 5 calendar windows
  (create_calendar_folds), every combo simulated on ALL 5 windows, no train/test, no purge/embargo, no IS, no overfit flag, no ROBUST label;
  winner = argmax mean per-window per-trade Sharpe (>= max(5,n_folds) trades), coordinate descent market by market + global grid argmax.
  -> worse than the claim describes; the claim's fix ("replace get_cpcv_paths + IS/OOS heuristic") would not touch it.
- NSGA-II indicator_optimizer.py has a GENUINE holdout mode (--cv, cv_mode="holdout", l.1858-1866, 2005-2014): optimises on train
  indices of folds 0-3 only, evaluates the chosen params post hoc on fold 4. That can detect overfitting (single holdout, indicator params only).
  Its --cv-full mode (l.1867-1869, 1706-1738, 2016-2025) optimises directly on the averaged OOS folds (same leak as the CPCV param optimizer).
  -> "the validation layer cannot detect overfitting" is too broad as a repo-wide statement; precise for the CPCV portfolio-parameter layer.
- No tests reference any CPCV module (grep tests/ for cpcv -> 0 .py hits).

## Step 3 — re-execution A (work/verify/R2_github/a_paths_and_sign.py; "C:/Users/user/anaconda3/envs/tradebot/python.exe" -B a_paths_and_sign.py)
- CPCVParameterOptimizer(5).get_cpcv_paths() -> 5 splits [([1,2,3,4],0) ... ([0,1,2,3],4)]; each fold tested once ->
  Lopez de Prado phi(N=5,k=1) = k/N*C(N,k) = 1 backtest path (the code's "5 paths" are 5 splits of ONE path). True CPCV N=6,k=2: 15 splits/5 paths.
- Standard grids at HEAD: CON 5184, SMART 15552, CARVER 11664, HYBRID 8748, MAX 8748 (MAX was 39,366 on 02-14/15 reports). quick: 16/32/64/32/64.
- Staged grids at HEAD: us_stock 162, european 108, futures 108, forex 72, cfd 108, leveraged 36 = 594 + global 108 = 702 per portfolio.
- compute_fold_metrics on 1 big winner (+3%, $150) + 6 small losers (-1%, -$3 each): net_pnl=+$132, per-trade Sharpe=-0.283.
  -> $-based consistency and per-trade-% Sharpe can disagree in sign (pnl is size*fx weighted, pnl_pct is not). Reproduces CON 02-22 pattern.

## Step 4 — scope of the proposed fix vs where live params came from
- config.yaml HEAD provenance tags: 41x "CPCV 2026-02-23" (per-market stop_atr_minimum/breakeven/partial_exit, "5/6 markets" =
  staged-only dimensions), 14x "2026-02-16" (several literally "Staged CPCV 2026-02-16"), 4x 02-13, 3x 02-14 (standard), 1x 02-18, 3x 03-03.
  => ~55/66 tagged lines from STAGED runs, which never call get_cpcv_paths and have no OOS at all. Fix as written misses them.
- Standard-mode Trade objects carry no timestamps (grep "entry_time=|exit_time=" in cpcv_parameter_optimizer.py -> 0) and the
  pipeline keeps only 11 sufficient stats per (symbol,fold,config) -> "daily annualised Sharpe vs SPY" is NOT a small add-on in
  standard mode (needs simulator + storage change). It is cheap only in staged mode (unified_engine trades have entry/exit_time l.575-576).
- PR net-negative arithmetic (HEAD): deletable = get_cpcv_paths 2642-2648 (7) + evaluate_param_set flag 2778-2796 (19) +
  aggregate_batch_results flag 2935-2944 (10) + multi flag 545-571 (27) = 63 LOC vs ~100 added (claim) -> +37 net, NOT net-negative.
  R2's own component estimates (notes/R2_github.md: PBO ~60, DSR ~40, combinatorial splits ~30) already sum to ~130 before nested
  selection and daily Sharpe. IS pooling cannot be deleted because nested selection NEEDS train-fold metrics.
  Net-negative only if (a) classed as new feature (CONTRIBUTING.md:135-139 exempts those) or (b) extra dead code deleted:
  _staged_fold_worker l.1084-~1122 (~39 LOC, no callers), dead backtest.walk_forward config (config.yaml 1044-1052, dataclass
  src/config/dataclasses.py:1142-1151, loader ~1161-1200) ~30 LOC.
- NSGA-II on-disk results (data/indicator_opt/results_*.json): cv_mode "full" only in 03-02 (asian), 03-03 (futures), 03-10 (forex:
  IS corr 0.0128 / OOS 0.0016 -> ratio 7.81 "OVERFIT", CHANGELOG v3.117.3, params NOT applied); 02-20/02-21/02-27/02-28/03-01/05-06 have
  NO cv_mode (all-data optimisation). The genuine --cv holdout mode was never used in any on-disk result. config.yaml:615 per-market
  indicator overrides come from the 02-21 run (no CV). So the repo's only "overfit" catches came from a leaky mode (ratio of two ~0 corrs).

## Step 5 — re-execution B: zero-edge grid pushed through the repo's OWN aggregation + flag + label + bootstrap
Script: work/verify/R2_github/b_null_grid_through_repo.py (copies in run_mu0/, run_mum05/; outputs out_mu0.txt, out_mum05.txt;
reports written to <copy>/null_results/, never to the repo). Commands:
  cd work/verify/R2_github/run_mu0   && "C:/Users/user/anaconda3/envs/tradebot/python.exe" -B b_null_grid_through_repo.py 20 5184 0.0
  cd work/verify/R2_github/run_mum05 && "C:/Users/user/anaconda3/envs/tradebot/python.exe" -B b_null_grid_through_repo.py 20 5184 -0.05
Unchanged repo code: cpcv_multi_portfolio.run_portfolio_cpcv + generate_comparison_report. Patched objects only: _simulate_fold_worker
(synthetic per-(symbol,fold) stats), ProcessPoolExecutor->ThreadPoolExecutor, get_grid (K=5184 dummies = CON grid), RESULTS_DIR (scratch).
Null: 60 symbols x 5 folds, Poisson(30) base trades/(sym,fold), r ~ MU + 1.5*t4/sqrt2 %, notional lognormal(2000, 0.8);
config keeps each trade w.p. U(0.4,0.95) and adds N(0,0.5%) -> highly correlated configs, ~1,200 OOS trades/fold.
| scenario (20 reps each)              | winner "OOS Sharpe" mean [min,max] | ROBUST | OK | OVERFIT | boot "Significant YES" | grid flagged | nested-selection OOS |
| MU=0 (true Sharpe 0)                 | +0.040 [+0.025, +0.065]            | 20/20  | 0  | 0       | 18/20                  | 1.9%         | +0.001 (sd 0.020)    |
| MU=-0.05%/trade (true Sharpe -0.032) | +0.008 [-0.008, +0.032]            | 15/20  | 5  | 0       | 0/20                   | 0.1%         | -0.030 (sd 0.019)    |
=> With ZERO edge the repo labels the winner ROBUST 20/20 and calls it "significant" 18/20; with a NEGATIVE edge it still labels ROBUST 15/20
and never OVERFIT, reporting a positive OOS Sharpe. Selection bias ~ +0.04 per-trade Sharpe units at ~1,200 trades/fold (scales ~1/sqrt(trades)).
Nested selection (choose on train folds, score test fold) recovers the truth (+0.001 vs 0; -0.030 vs -0.032). CONFIRMS the core claim
and the "nested selection" part of the fix. Caveat: synthetic null, IS = exact union of other folds' trades (real IS re-simulates the
concatenated train_df); does not speak to whether any real portfolio has edge (MAX 0.255 at 1,311 trades not simulated).

## Verdict: WEAKENED (core mechanism confirmed + reproduced; breadth, fix scope/effort/net-negative overstated)
Confirmed: C(5,1) leave-one-fold-out (= 1 LdP path, not 5); no fitting on train folds; winner = argmax OOS Sharpe among non-flagged
combos with >=5 trades; per-trade non-annualised Sharpe (standalone optimizer even prints "(annualized)", l.3092); consistency on $ PnL;
02-22 CON/CARVER/HYBRID ROBUST at -0.035/-0.070/-0.033 by the code of d3c583d; no DSR/PSR/PBO/CSCV anywhere; null grid -> ROBUST 20/20.
Overstated: (1) "validation layer" as a whole: NSGA-II indicator_optimizer has a real holdout mode (--cv; never used on disk) and its
leaky --cv-full mode did flag forex (7.81x, params not applied). (2) The fix misses STAGED mode (no OOS at all, ~55/66 CPCV-tagged
live config lines). (3) Daily Sharpe vs SPY is not cheap in standard mode (no trade timestamps). (4) "~100 lines" < R2's own
component estimates (~130+). (5) Net-negative: 63 deletable LOC vs ~100+ added -> false for a maintenance PR unless classed as
new feature or extra dead code (_staged_fold_worker ~39, walk_forward config ~30) is deleted. (6) DSR "N_trials = grid size":
too conservative for correlated configs, too lenient across the >=8 dated CPCV runs (02-13..03-03) + NSGA runs.
Guardrail: git -C <repo> status --porcelain -> empty (clean). data/cpcv_results unchanged (4 .md). No file left in repo.

## Addendum (after advisor review)
- Flag-rate gap: null flagged 1.9% / 0.1% of grid vs real 02-22 31% (CON) / 89% (CARVER) / 37% (HYBRID). Does not rescue the flag: real
  flags respond to fold-to-fold variation of a fixed rule and to the IS re-simulation on concatenated train_df (gaps, warm-up), which the
  null (IS = exact union of folds) cannot produce; the winner is always drawn from the UNflagged set, so selection bias stays invisible.
- Part of the fix that holds: in standard mode nested selection is cheap (batch_metrics already hold per-split IS stats; ~10 lines in b_null...py).
- Config lines are "tagged" by staged runs (provenance comments); v3.141.0 later changed some breakeven values, so tags may be stale.
- N_trials critique is a methodological judgement, not a code finding.
- "0.301/0.253/0.241/0.087/0.053" (background MAX/SMART/HYBRID/CON/CARVER) found in no on-disk .md/.json/.yaml outside claude-web/_Legacy
  (grep -rn ... --include=*.md|json|yaml) -> claim's last evidence line holds; ROADMAP.md:19 says "all 5 portfolios ROBUST" (per B1 note).
