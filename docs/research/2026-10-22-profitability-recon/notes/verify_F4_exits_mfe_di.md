# verify F4_exits — "Losers never got going, and winners gave back most of their run-up" (data-integrity lens)

Verifier: adversarial, data-integrity lens. Started 2026-10-22 ~23:00 local. Status: COMPLETE (verdict WEAKENED, section 4). Repo git status --porcelain: empty.
Work dir: C:/Users/user/AppData/Local/Temp/claude/C--Users-user-OneDrive-Dokumente-13-Claude-ai-Personal-Tradebot/20ca5cfc-99be-4486-b6ab-7a3076fe9f95/scratchpad/recon/work/verify/F4_exits/mfe_di/
Python: "C:/Users/user/anaconda3/envs/tradebot/python.exe" -B <script>, cwd = work dir.

Claim: "Losers never got going, and winners gave back most of their run-up."
Evidence given: 449 gross losers: 37% reached +0.5% MFE, 17% +1%, 3% +2%; green-then-red losers are trailing exits 105/105;
only 14% of STOP_LOSS exits reached +0.5%, 64% peaked within the first hour (1h bars); TRAILING_STOP gave back median 83%
of MFE (1.62% -> +0.19%); winners overall gave back 38%.

## 1. Re-execution (exact copy; only change W in f4_common.py -> mfe_di)
- Copied f4_common.py, f4_prep.py, f4_params.py, f4_part1.py, config_window_0a877be.yaml from work/F4_exits/.
- Ran f4_prep.py > f4_prep.log; f4_params.py > f4_params.log; f4_part1.py > f4_part1.log (rc=0 all, empty stderr, 23 s).
- diff --strip-trailing-cr vs F4's logs (copied to mfe_di/orig/): all three IDENTICAL. Every number in the evidence
  reproduces: 166/77/14 of 449 losers (37.0/17.1/3.1%); TRAILING_STOP losers 105, all MFE>=0.5; STOP_LOSS 21/147 (14%);
  STOP_LOSS first-bar peak 64% (n=130); TRAILING_STOP giveback median 0.83 (MFE 1.62 -> ret 0.19, n=345); winners 0.38.

## 2. Data-integrity checks (in progress)
Script: mfe_di/di_checks.py -> di_checks.log (rc=0).
- A. Labels/duplicates: raw exit_reason -> exit_reason_norm crosstab is clean (enum prefix + calendar detail collapse only);
  0 duplicate ids, 0 duplicate (portfolio,symbol,entry_ts,exit_ts). 9 losers exactly 0.00 gross, 20 within +-0.05% (16 trailing).
- B. MFE NULL->0: 132 NULL MFE, ALL among losers (29% of losers; 59/147 STOP_LOSS). Legit: Position.mfe starts at 0.0 and
  is max(mfe, pct), DB writes 0.0 as NULL. 11 of them held < 0.1 h. Of the 108 NULL-MFE losers with a 1h path, 41% have a
  1h-bar MFE >= 0.5 (F4 anchor) -> recorded MFE=0 means "no green scan tick", not "never above entry".
- C. Consistency MAE <= ret_gross_pct <= MFE holds for 892/892 (tol 0.02pp), both batches -> recorded MFE/MAE are internally
  consistent with the exit (no unit/scale bug). Backfill vs live: losers MFE>=0.5 33% vs 40%.
- D. 105/105 is a tautology: ALL 345 TRAILING_STOP exits have MFE >= be_trigger (min 0.502) because the trail only arms after
  breakeven. The green-then-red losers (MFE>=0.5, n=166) are 63% trailing (105), plus STOP_LOSS 21, FRIDAY 18, EOD 14, TIME 8.
- E. Partials: 156 trades flagged had_partial_exit (103 TRAILING, 37 TARGET); 26/105 trailing losers had a partial leg; of the
  26 final-leg losers with an attributable leg, 24 are position-level WINNERS (median -0.67% -> +0.45%). 281/324 pre-04-28
  trades are in partial-taking portfolios where legs are unobservable.
- F. Giveback (MFE>=0.5): winners 0.38 (F4) | excl partial 0.42 | position-level 0.42 | vs 1h-bar MFE 0.42 | all 443 winners
  0.37; share of winners giving back >50%: 41-44%. Pooled: winners kept 64% of summed MFE. TRAILING_STOP 0.83 includes 105
  losers (giveback 1.22); trailing winners only 0.65; trailing position-level 0.72.
- G. 1h-bar MFE (F4 anchor = next 1h open): losers >=0.5 57.7% (f4 incl exit bar) / 59.1% strict (exit bar dropped) vs
  recorded 40.9% on the same 345; STOP_LOSS strict 41.5% vs recorded 21.3% (same 94); US STOP_LOSS 50% vs 18% (same 50).
  CAVEAT: next-bar-open anchor is later/lower than the fill if price fell after entry -> needs a DB-anchored check (next).
- H. First-hour peak: 36/130 STOP_LOSS have a single bar in the window (argmax=0 by construction); excluding them 50%;
  by #bars: 1:100%, 2:86%, 3-4:48%, 5-8:40%, 9+:19%.
- I. Cluster-weighted: losers >=0.5 37.0% [30.5,43.4] (245 union clusters); STOP_LOSS 14.3% [8.6,20.8] (101 clusters);
  deduplicated 1/cluster 38.4% -> duplicates do not move the shares.

## 3. DB-anchored check (resolves the G anchor caveat) — mfe_di/db_anchor.py
Run: db_anchor.py contain > db_anchor_contain.log ; db_anchor.py ratio > db_anchor.log (rc=0). US stocks only (USD, no FX).
(Fixed my own bug first: object column of numpy bools -> .mean() did logical-OR sums; cast to bool.)
- Time/basis alignment: DB entry price lies inside the 1h bar containing entry_ts for 98.6% of 364 US trades (29.7% for the
  bar 1h earlier) -> UTC alignment of bars vs trades is correct; 5 misses are post-window splits (e.g. CRWD 428 vs 106).
- Measure: anchor = DB entry price; window = 1h bars starting >= entry_ts and ending <= exit_ts (no entry/exit-bar
  contamination) -> lower bound on the path MFE. Paired with recorded MFE on the same trades:
  * US STOP_LOSS (n=50): >=0.5% recorded 18% vs DB-anchored 1h 46% (max of both 48%); >=1% 0% vs 10%.
  * US losers (n=120): >=0.5% 41% vs 56%; >=1% 20% vs 28%.
  * US winners (n=111) sanity: >=0.5% recorded 98% vs 1h 94% -> the bar measure does NOT inflate (it is a lower bound).
  * Same with the |close/entry-1|<=1% basis filter: STOP_LOSS 19% vs 45% (n=47); losers 39% vs 55% (n=100).
  * Subset bias: strict window needs >=1 full bar (median hold 3.2 h vs 1.3 h for all US STOP_LOSS) -> only the paired gap
    is interpretable, not the level.
- 5m cross-check (bot's own cached 5m frames, 2026-05-18..22, 82 US trades): DB entry price matches the 5m bar at entry_ts-5min
  93% (lag 0: 73%) -> logged entry_ts is ~0-5 min after the price observation (scan-start price); exit best at lag 0 (83%).
  Strict 5m window, DB anchor: US STOP_LOSS (n=27, ~18 clusters) >=0.5% recorded 7% vs 5m 48%; median MFE 0.12 vs 0.47;
  >=1% 0% vs 11%. Losers (35): 23% vs 54%. Winners (47): 98% vs 100%, median 2.26 vs 2.25 (agree).
- Reading: the recorded MFE (1m close sampled at ~5-min scans) understates how far LOSERS went green (brief spikes between
  scans), while it matches winners. On price paths, about half of US stop-loss trades touched +0.5% before failing, but
  very few reached +1% (10-11%) — "barely got going", not "never got going". The 14% is right as "what the bot's scan saw"
  (which is what breakeven arming used).

## 4. Verdict: WEAKENED
- Reproduces exactly (all cited numbers). No label, duplicate, unit or timezone defect.
- "Losers never got going": overstated. 37% of losers had a green scan tick >= +0.5% (cluster CI 30-43%); on DB-anchored bar
  paths roughly half of US losers and stop-losses touched +0.5%; only +1% is rare (stop-losses 0-11%). 132/449 losers carry
  MFE NULL->0 (= no green scan tick, not "never above entry").
- "64% peaked within the first hour": partly mechanical (36/130 single-bar windows; 50% without them; 19% with 9+ bars).
- "105/105": tautology (trail arms only after breakeven -> all 345 trailing exits have MFE >= trigger); green-then-red
  losers are 63% trailing (105/166). 24 of 26 trailing "losers" with an attributable partial leg are position-level winners.
- "Winners gave back most": contradicted by its own evidence: winners' median giveback 0.38 (0.37-0.42 across recorded/
  position-level/excl-partial/1h-bar variants; 41-44% of winners gave back >50%; pooled winners kept 64% of summed MFE).
  Only TRAILING_STOP exits gave back most (0.83, inflated by 105 losers; trailing winners 0.65; position-level 0.72).
