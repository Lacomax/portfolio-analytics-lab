# verify_B1_fidelity — adversarial check of B1 claim "Feb-2026 ROBUST is a label, not evidence of edge"

Lens: code-reading. Repo read-only (HEAD 39e8faf). Scripts: C:/Users/user/AppData/Local/Temp/claude/C--Users-user-OneDrive-Dokumente-13-Claude-ai-Personal-Tradebot/20ca5cfc-99be-4486-b6ab-7a3076fe9f95/scratchpad/recon/work/verify/B1_fidelity/
Verdict: WEAKENED (core confirmed; provenance of live params misattributed; "no persisted results" imprecise).

## Confirmed (reproduced / code path verified)
- comparison_2026-02-22.md l.10-14 + CI table: CON -0.035 [-0.042,-0.030], CARVER -0.070, HYBRID -0.033, all "ROBUST"; MAX 0.255 "OK" (not ROBUST).
- Label logic (cpcv_multi_portfolio l.777-797 HEAD): winner = first non-overfit combo with >=5 OOS trades in list sorted by OOS Sharpe desc;
  ROBUST = not overfit AND consistency >= 0.6; consistency = share of 5 paths with net $ PnL > 0 (cpcv_parameter_optimizer l.625-631).
  No significance test. Identical logic in the code that produced the reports: d3c583d (02-21, produced 02-22 report at 12:17 UTC;
  only diff vs HEAD is the hard-coded "91 symbols" header), 881adb3 (02-14), cdf390d/2ccc962 (02-15).
- Paths are C(5,1)=5 (get_cpcv_paths l.2642-2648), i.e. purged 5-fold, not combinatorial.
- Grid totals: 49,896 on 02-22 (5184/15552/11664/8748/8748); 80,514 on 02-14/02-15 (MAX 39,366). count_trials.py re-run: standard 49,896, staged 702/portfolio (3,510).
- Standalone cpcv_parameter_optimizer.main also ranks by OOS Sharpe (l.3494-3517): no code path fits on train folds.
- DSR/PSR/PBO: no hit in any .py at HEAD (incl. archive/, scripts/) nor at 398459f..2de1814 (only "Deflationary Shock" stress scenario).
  DSR appears only in claude-web conversation notes as planned "Para v4".
- Staged mode: run_staged_cpcv (HEAD l.1129-1344) evaluates each combo on all 5 calendar windows, keeps best mean Sharpe (l.1265-1289) = in-sample;
  metric = UnifiedSimulator.simulate_batch -> _compute_metrics (unified_engine l.303) on Trade.pnl_pct = Position.get_pnl_pct (price-only,
  entry=raw close*fx l.699; spread/slippage/commission are only in the $ commission) -> fully gross. Same at 5004be3/a0cc613/2de1814;
  run_staged_cpcv byte-identical a0cc613 == 2de1814 == HEAD. VIX fixed 20.0 (l.998). Staged mode prints no ROBUST/OK status.
  Note: l.1114 (_staged_fold_worker) is dead code (no callers); the live path is unified_engine l.303 (same formula).
- Standard mode metric is NET pnl_pct (cpcv_parameter_optimizer l.2541-2554) under the old (understated) cost model.

## Corrections
1. Live params were NOT mainly set by the v3.80.0 (02-22) staged run. Its 8 "CPCV 2026-02-22" config lines (all stop_atr_minimum, inside
   commit 5004be3) were all replaced ~23 h later by commit 2de1814 (2026-02-23 20:23, v3.86.0 "config.yaml: CPCV 2026-02-23 per-strategy
   override updates"): 51 lines tagged "CPCV 2026-02-23", 0 "02-22" tags left. At live start (c423e5a, 2026-04-15) config.yaml tags:
   41x CPCV 2026-02-23, 14x 02-16, 4x 02-13, 3x 02-14, 3x 2026-03-03 (f7ed987, v3.106.0: HYBRID eu BE 0.5->1.0, cfd PE 2.0; CARVER cfd
   BE 1.0, stop_atr 6.0, PE 2.0), 1x 02-18. The 02-23 run is staged mode by structure (per-market overrides for exactly the 6
   STAGED_MARKETS, "N/6 markets agree" wording, stop_atr_minimum only exists in the staged grid, no comparison_2026-02-23.md) and ran on
   identical staged code -> the in-sample/gross mechanism still applies, but to a different (later) run plus 02-16 staged and 02-13/14
   standard (OOS-selected) runs. trailing_stock "CPCV 2026-02-23 confirmed" lines cannot come from a search: trail is not a staged grid
   dimension at a0cc613 (MarketParams.trail_atr_mult is copied from production config).
2. "Left no persisted results": the staged code at 5004be3/a0cc613/2de1814 DID write data/cpcv_results/{pf}_staged_{date}.json
   (HEAD l.1712-1731). None survive (data/cpcv_results and both backups data_post_cutover_backup_20260427T0741/, data_pre_v4db_backup_/
   hold only the 4 comparison_*.md). Standard-mode per-portfolio JSONs ({pf}_{date}.json) are also gone. No log of any staged run in logs/.
3. ROADMAP.md l.19 "Last run 2026-02-22 (staged, 452 symbols, 513 min), all 5 portfolios ROBUST" is unsupported: staged code emits no
   label; the only 02-22 report (standard) has MAX "OK" and 3 negative Sharpes. The memory figures 0.301/0.253/0.241/0.087/0.053 match
   no on-disk report (02-14: 0.380/0.243/0.227/0.072/0.060; 02-15: 0.373/0.235/0.248/0.071/0.077). "CARVER overfit 28%" matches 02-14.
4. Side note for B1 report: "91 symbols" in the 02-14/15/22 headers is a hard-coded string (d3c583d l.~690); the universe was loaded
   from validated_watchlist.json, expanded to 452 on 02-20, so the 02-22 standard run's true symbol count is unknown.

## Alternative specifications [alt_spec_0222.py]
- Bootstrap CI recomputed from the printed (2-dp) path Sharpes with the repo's own routine (seed 42): CON [-0.042,-0.030] (exact),
  SMART [0.034,0.128], CARVER [-0.136,-0.008], HYBRID [-0.048,-0.018], MAX [0.162,0.392]. Percentile bootstrap of a 5-point mean is
  bounded by min/max of the 5 values -> not a significance test. t(4) CI: CARVER [-0.169,0.029] spans 0; others keep sign.
- Naive multiple-testing threshold E[max null] ~ (1/sqrt(n))*Phi^-1(1-1/N): SMART 0.086 beats N=15,552 only if n_eff >= ~1,982 trades
  (reported 3,566 pooled); MAX 0.256 beats N=8,748 if n_eff >= ~207 (reported 1,311). Inconclusive: trades pooled across per-symbol
  $10K sims and overlapping time are not independent, grid trials are highly correlated, and MAX $ PnL is positive in only 2/5 paths.
  Per-combo results needed for a real DSR were not kept -> DSR not computable now.

## Addendum (after advisor review, ~21:40)
- FIX: "stop_atr_minimum only exists in the staged grid" was imprecise. Correct discriminator: build_market_grid (which has
  stop_atr_minimum in both its staged and non-staged branches) is only called with staged=True (cpcv_multi_portfolio l.1197 in
  run_staged_cpcv, l.1475 banner); the standard-mode ParamSet (cpcv_parameter_optimizer l.283+) has no stop_atr_minimum and no
  per-market dimension. So per-market stop_atr_minimum / "N/6 markets agree" overrides can only come from --staged runs.
- 02-16 staged code (9bb1038, 0128dcf): run_staged_cpcv differs from a0cc613 only by line wrapping; same best-mean-Sharpe selection,
  gross pnl_pct (get_pnl_pct, entry = raw close*fx), VIX 20.0, and {pf}_staged_{date}.json writer. So the in-sample/gross mechanism
  covers the 02-16 (14 live-start lines) and 02-23 (41 lines) staged runs. 02-13/02-14 lines (7) came from standard mode
  (OOS-ranked, net pnl_pct under the old cost model). f7ed987 (03-03, 3 lines) is unreadable here (git mmap error): mode not verified.
- data/cpcv_results is gitignored (.gitignore:91 `data/*`); nothing there was ever tracked, so neither JSONs nor caches are recoverable
  from git. "No persisted results" is true on disk; the code did write them at the time (clarification, not a refutation).
- Selection nuance: winner = max OOS Sharpe among combos NOT flagged overfit (flag uses IS Sharpe) with >= 5 OOS trades. Train folds
  shape the eligible set by exclusion only; ranking is on test folds. CARVER 89% overfit-flagged -> its negative winner partly reflects
  that higher-OOS combos were excluded.
- DSR history: another verifier's sweep (work/verify/B1_fidelity/history_grep_dsr*.txt) finds only src/stress/tester.py and
  archive/.../stress/tester.py ("Deflationary Shock") across all readable revisions; ~517 revision greps failed with mmap errors.
- Accident: I overwrote notes/verify_B1_fidelity.md at 21:33:35 (pre-existing content of another agent lost); left a pointer there.
- Guardrail: git -C <repo> status --porcelain -> empty (clean) at ~21:40.
