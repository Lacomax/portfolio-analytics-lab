# verify_B1_fidelity_robust_empirical — adversarial check (EMPIRICAL lens) of B1 claim
# "Feb-2026 ROBUST is a label, not evidence of edge"

(My earlier notes in notes/verify_B1_fidelity.md were overwritten by a sibling verifier; this file replaces them.)
Status: FINAL (verdict WEAKENED, see bottom). Work dir: C:/Users/user/AppData/Local/Temp/claude/C--Users-user-OneDrive-Dokumente-13-Claude-ai-Personal-Tradebot/20ca5cfc-99be-4486-b6ab-7a3076fe9f95/scratchpad/recon/work/verify/B1_fidelity/robust_empirical/
Python: "C:/Users/user/anaconda3/envs/tradebot/python.exe" <script> (run from that dir).

## E1. count_trials.py re-run (copied unchanged from work/B1_fidelity/) -> count_trials_output.txt
- Standard grids at HEAD: CON 5,184 / SMART 15,552 / CARVER 11,664 / HYBRID 8,748 / MAX 8,748 = 49,896 (= Grid column of the
  02-22 report). 02-14/15 reports: MAX 39,366 -> 80,514. Staged: 702 per portfolio (6 markets 36..162 + global 108) = 3,510.

## E2. Code identity across versions [diff_blocks.py -> diff_blocks_output.txt]
- AST-normalised diff, generating blob a500102 (e1779e7, unchanged through d3c583d) vs a0cc613 vs 2de1814 vs HEAD:
  label/winner block, overfit block, path pooling, _bootstrap_sharpe_ci, run_staged_cpcv, ParamResult.consistency,
  get_cpcv_paths, UnifiedSimulator._compute_metrics, Position.get_pnl_pct -> ALL IDENTICAL. HEAD functions are valid fixtures.
- Feb unified_engine (a500102/a0cc613/2de1814): entry_price = close*fx (l.724/688), pnl_pct = pos.get_pnl_pct(exit) -> price-only.

## E3. Label fixture through the REAL run_portfolio_cpcv + generate_comparison_report [fixture_label.py -> fixture_label_output.txt]
- Only the fold worker is mocked (returns sufficient stats built from the 02-22 per-path line); RESULTS_DIR -> scratch
  (data/cpcv_results listing unchanged before/after).
- Reproduces the 02-22 rows: CON -0.036 ROBUST (IS/OOS 0.55, cons 80%), SMART +0.086 ROBUST, CARVER -0.070 ROBUST, HYBRID -0.032 ROBUST,
  MAX +0.256 OK (cons 40%); CI CON [-0.042,-0.030] exact, SMART [0.034,0.128], CARVER [-0.136,-0.008], HYBRID [-0.048,-0.018],
  MAX [0.162,0.392] (diffs vs report = 2-dp rounding of printed path Sharpes).
- A higher-OOS CON combo (+0.05, IS/OOS 2.5) is overfit-flagged and skipped -> the -0.036 combo wins and is labelled ROBUST.
- Contrast: identical Sharpes, only $ path signs changed -> SMART ROBUST->OK (2/5 $>0), MAX OK->ROBUST (4/5 $>0), HYBRID WEAK (0/5);
  CARVER IS/OOS 0.55->0.45 -> OVERFIT. => The label is a function of $-sign counts and the IS/OOS ratio only; Sharpe sign/size never enters.
- t(4) CI on the same 5 path Sharpes: CARVER [-0.169,+0.029] spans 0; percentile bootstrap of n=5 is bounded by min/max of the 5 values.

## E4. DSR / multiple-testing search
- Working tree (HEAD, incl. archive/, _Legacy/, tests/, scripts/): no .py hit for deflat|DSR|PSR|probabilistic sharpe|haircut|bonferroni|
  reality check|PBO|expected_max_sharpe|multiple testing.
- Every readable commit before 2026-03-01 (1,139 ok, 10 mmap errors) [history_grep2.sh -> ../history_grep_dsr_pre_mar.txt]: 734 (rev,file)
  hits for /deflat/ — ALL are the "Deflationary Shock" stress scenario in src/stress/tester.py / archive/src_unused_2026-02-05/...;
  re-grep of all 734 items with a narrow DSR pattern (deflated|deflat.*sharpe|probabilistic.sharpe|DSR|PSR) -> 0 hits.
- Pinned Feb commits e670572..2de1814: git grep works (positive control) and returns no DSR hit. Commits >= ed007d1 (2026-03-09):
  git grep fails with "fatal: mmap failed" -> not checkable in history; HEAD working tree is clean of DSR.

## E5. Staged mode under a zero-edge null, REAL run_staged_cpcv [fixture_staged_null.py -> fixture_staged_null_output.txt]
- UnifiedSimulator.simulate_batch replaced by zero-edge noise (per-window Sharpe sigma=0.05, one-factor rho), 2 synthetic symbols,
  CONSERVATIVE, 30 seeds per rho; real coordinate descent over 6 markets (36..162 combos) + global (108).
- Returned dict keys: best_config, market_results, portfolio; market_results[m] keys: best_params, best_sharpe, elapsed, n_combos,
  pruned, total_trades -> no status / ROBUST / overfit field (confirms "emits no ROBUST status").
- Reported best_sharpe per stage under the null: rho=0 mean +0.047..+0.060, positive in 30/30 seeds for every stage;
  rho=0.5 +0.028..+0.037 (30/30 positive); rho=0.9 +0.008..+0.012 (70-80% positive).
  Same chosen config on 5 FRESH windows: mean -0.002 (rho 0/0.5/0.9). => staged "Sharpe" is an in-sample maximum (selection bias
  ~2.3 SE of the 5-window mean at rho=0), not an OOS estimate. CONFIRMED.

## E6. Staged objective gross of fees, REAL unified engine [fixture_gross.py -> fixture_gross_output.txt]
- Synthetic random-walk SAP.DE (4h), long signal every 20 bars, production SimConfig CONSERVATIVE & CARVER, seeds 1-3,
  commission patched in the engine: zero / repo calculate_commission (current tiers) / 25x.
- Matched trades zero-vs-repo (same entry/exit time+price+shares): 7..33 per run, pnl_pct IDENTICAL in 100%, $ pnl differs exactly
  by the fees (residual 0.000000). With repo fees: net $ < 0 in 6/6 runs (-53..-669) while the ranked Sharpe stays +0.06..+0.74;
  10-13 trades per run with pnl_pct>0 but net pnl<0. Fees reach the objective only second-order (cash/sizing changes the trade set:
  n 37->38, 62->59; at 25x n collapses to 12-17). CONFIRMED (gross of commission; entry/exit at bar close, no slippage).

## E7. Provenance of the live params (config.yaml CPCV date tags) [git show <rev>:config.yaml | grep -o "CPCV 2026-..-.."]
- a500102: 02-11 x1, 02-13 x4, 02-14 x5, 02-16 x39, 02-18 x2. 5004be3 (v3.81.0 commit that carries v3.80.0): + 02-22 x8 (all stop_atr_minimum).
- 2de1814 (2026-02-23 20:23, "config.yaml: CPCV 2026-02-23 per-strategy override updates"): 02-22 x0, 02-23 x51
  (stop_atr_minimum 18, breakeven_pct 16, partial_exit_pct 13, trailing_stock 3; per-market overrides for exactly the 6 STAGED_MARKETS,
  "N/6 markets agree" wording) -> staged signature. HEAD: 02-23 x41, 02-16 x14, 02-13 x4, 02-14 x3, 02-18 x1, 03-03 x3, 02-22 x0.
- => The v3.80.0 (02-22) staged params did NOT reach live trading; they were overwritten ~23 h later by a 02-23 staged run
  (same run_staged_cpcv code, AST-identical at 2de1814), plus older 02-16 staged and 02-13/14 standard-mode values.
  The mechanism (in-sample, gross) survives; the attribution "the staged run that set the live params (v3.80.0)" is wrong.

## E8. Null-selection Monte Carlo of the standard-mode pipeline [null_mc.py 300 -> null_mc_output.txt, null_mc_table.txt]
- Zero-edge combos (N = real grid size per portfolio), 5 paths, one-factor correlation rho in {0,.5,.9,.99}; noise sigma per path
  'trade' = 1/sqrt(trades/5) (iid trades; anti-conservative) or 'path' = SD of the 5 printed path Sharpes; IS model 'loo'
  (IS = mean of the other 4 paths, i.e. an un-fitted combo => IS==OOS) or 'indep'. 300 seeds per cell, 80 cells, 172 s.
- Replica validated: 30/30 draws give the same winner OOS Sharpe / label / CI flag as the REAL run_portfolio_cpcv +
  generate_comparison_report (mocked worker); vectorised CI vs repo _bootstrap_sharpe_ci: max |diff| 4.0e-16, 0 sign
  disagreements in 2,000 inputs [check_fast_ci.py] (V0 "417/500 exactly equal" = float summation order only).
- Under the null: P(winner labelled ROBUST) = 0.99-1.00 at rho<=0.5, 0.80-0.88 at rho=0.9, 0.55-0.64 at rho=0.99.
  P(CI "Significant? YES") = 1.00 at rho=0, 0.83-0.91 at 0.5, 0.32-0.41 at 0.9, 0.12-0.18 at 0.99 (nominal 2.5%): the 5-point
  percentile bootstrap is a 12-18% false-positive test even with ~no selection.
- CON -0.035 / CARVER -0.070 / HYBRID -0.033: P(null winner <= observed) <= 0.017 in all 48 cells (0.000 in 44; non-zero only
  CARVER path rho .9/.99 = 0.007/0.010/0.017 and HYBRID trade rho .99 = 0.003):
  the best ELIGIBLE combo's per-trade %-Sharpe is below the zero-edge selection band. The $ metric disagrees (CON +$15,779 with
  4/5 paths $>0, HYBRID +$8,494, CARVER +$1,610), the null forces $ sign = Sharpe sign, and CARVER's winner comes from the ~11%
  left after a non-random IS-vs-OOS overfit exclusion that neither IS model reproduces => says nothing about NET edge; side note only.
- SMART +0.086 (ROBUST): P(null >= obs) trade-spec 0.000-0.007 at every rho; path-spec 1.000 (rho 0), 0.31-0.33 (0.5),
  0.02-0.03 (0.9), 0.003 (0.99). MAX +0.255 ("OK", not ROBUST): trade-spec 0.000; path-spec 0.38-0.45 (0), 0.05-0.10 (0.5),
  0.003-0.010 (0.9), 0.000 (0.99). => SMART/MAX are explained by selection alone only if combos are weakly correlated AND noise is
  path-level; with realistic high combo correlation they sit above the null band. Inconclusive, not "no signal": per-combo
  results (needed to estimate rho / a real DSR) were not kept. Caveats: MAX $ PnL negative in 3/5 paths (+$551 on 1,311 trades);
  standard mode = per-symbol $10K sims, old cost tier, no calendar exits; these standard-mode params are not what went live.
- Resolution/multiplicity: 300 seeds -> "0.000" means p < 1/300 (~0.003 floor). Family >= 5 portfolios x >= 4 recorded runs
  (02-14, 02-15, 02-22, 02-27) ~ 20 tests -> Bonferroni 0.05/20 = 0.0025: none of the SMART/MAX cells (0.003-0.03, or <0.0033 at
  the resolution floor) is significant family-wise. MAX was "OK" on 02-22, not ROBUST, so it is outside the ROBUST sentence.
  => SMART is "inconclusive, not shown"; this supports the claim's direction rather than carving out an exception.

## Verdict: WEAKENED (core mechanism CONFIRMED by running the real code; one wrong attribution + two imprecisions)
- Confirmed: (1) negative OOS Sharpe -> ROBUST reproduced through the real code; label depends only on $-sign path count + IS/OOS
  ratio; (2) winner chosen by OOS (test-fold) Sharpe; 49,896 / 80,514 trials; (3) no DSR/PSR anywhere (HEAD + every readable
  pre-March commit); (4) staged = in-sample best-mean selection, gross pnl_pct, no status field; (5) zero-edge null -> ROBUST
  55-100%, CI "YES" 12-100%.
- Wrong: "the staged run that set the live params (v3.80.0)": its 8 "CPCV 2026-02-22" lines were all overwritten ~23 h later by
  2de1814 (51 "CPCV 2026-02-23" lines, staged signature); live config = 02-23 x41, 02-16 x14, 02-13/14 x7, 02-18 x1, 03-03 x3.
  Mechanism still applies (run_staged_cpcv AST-identical at 2de1814).
- Imprecise: "left no persisted results" -> code wrote {pf}_staged_{date}.json at every pinned version; none survive (data/ ignored,
  dir mtime 2026-04-17) = unverifiable, not never written. "max over 5,184-15,552" -> max among non-overfit with >=5 trades.
- Not a carve-out: SMART +0.086 / MAX +0.255 sit above the zero-edge selection band only under high combo correlation (rho>=0.9)
  or iid-trade noise (per-cell p 0.003-0.03 or below the 1/300 floor), none significant after ~20-test Bonferroni; under low
  correlation + path-level noise they are fully explained by selection. SMART = inconclusive, not shown; MAX was "OK" (not ROBUST),
  $ negative in 3/5 paths; old cost tier; not the live params.
- Status: FINAL (verdict WEAKENED). Final guardrail check recorded in the structured return.
- Guardrail: git status --porcelain empty, rc=0 (checked ~21:55); data/cpcv_results unchanged (4 .md files, dir mtime 2026-04-17).
