# verify F4_exits — family-A exit replay claim (data-integrity lens)

Verifier: adversarial, data-integrity lens. Started 2026-10-22 22:50 local. Status: IN PROGRESS.
Claim under test (F4_exits): "No exit-rule change rescues the trades. Replayed on 1h bars, every variant of the bot's exit family
changes per-trade expectancy by at most 0.16 pp, no contrast survives BH, and every variant stays net-negative."
Work dir: C:/Users/user/AppData/Local/Temp/claude/C--Users-user-OneDrive-Dokumente-13-Claude-ai-Personal-Tradebot/20ca5cfc-99be-4486-b6ab-7a3076fe9f95/scratchpad/recon/work/verify/F4_exits/replay_di/
Python: "C:/Users/user/anaconda3/envs/tradebot/python.exe" -B <script>, run from that folder.

## 1. Re-execution (exact copy, only the output dir changed)
- Copied f4_common.py, f4_prep.py, f4_params.py, f4_replay.py, config_window_0a877be.yaml from work/F4_exits/ into the verify dir;
  the only edit is `W = f"{R}/work/verify/F4_exits/replay_di"` in f4_common.py (so F4's files are not overwritten).
- Ran: f4_prep.py > f4_prep.log; f4_params.py > f4_params.log; f4_replay.py > f4_replay.log (all rc=0, empty stderr, ~55 s total).
- `diff` against F4's outputs: f4_prep.log, f4_params.log, f4_replay.log, replay_famA_summary.csv, replay_famB_summary.csv,
  hcurve_summary.csv are all byte-IDENTICAL. The family-A numbers in the claim reproduce exactly (n=563; NO_FRIDAY -0.039
  [-0.166,+0.077]; NO_EOD -0.008; NO_CALENDAR -0.116; NO_BREAKEVEN -0.155 [-0.365,+0.042]; STOPx0.5 +0.052; STOPx2 -0.035;
  BASE+SIGREV -0.077 [-0.159,-0.003] p 0.046 q_BH 0.464; BASE gross -0.044 [-0.275,+0.188], net rec -0.677, net 0.25% -0.294;
  corr 0.681).

## 2. Input integrity checks (di_checks.py -> di_checks.log; per-trade di_checks_pertrade.parquet)
- Duplicates: 0 duplicate ids, 0 duplicate (portfolio,symbol,entry_ts), 0 same-portfolio overlapping holdings. Family A = 563 trades on
  388 distinct (symbol, direction, replay entry bar) paths (max multiplicity 5 = the 5 portfolios on one signal).
- Timestamps: OHLCV index is UTC bar-start (P1); DB-price-in-bar containment peaks at shift 0 for exits in every venue (EU 98%,
  US/UK/futures 100%) and for entries in US (99%), APAC (91%), UK (88%), futures (94-97%). EXCEPTION: EU ENTRY prices fit the
  bar containing entry_ts only 75% of the time (still the highest shift; -1h 68%) and the PREVIOUS bar is closer on median distance
  (0.33% vs 0.41%) -> consistent with DB EU entry prices being stale 4h forming-bar signal prices rather than the price at entry_ts
  (inference, not proven). That would contaminate DB ret_gross for EU (and the replica-corr check), NOT the replay, which uses only
  bar prices (next 1h open). No timezone offset anywhere.
- Sessions: 1h bars are regular-session only (US 09:30-15:30 starts, EU 09:00-17:00, UK 08:00-16:00, APAC 09:00-16:00 local).
- Calendar timing: DB FRIDAY_CLOSE exits are at 15:30-15:41 local in every venue ("<region> after 15:30"); replay fills at the
  open of the first bar >= 15:30 local = 15:30 for US (exact), 16:00 for EU/UK/AU (~25-30 min late). EOD_CLOSE live: EU ~17:15-17:30
  Paris, NO 16:12-16:20; plus the two batch events F4 already flagged (US "Market closed" Thu 20:03 local; JP Fri 14:45 local, which
  the Mon-Thu replay rule cannot produce). Minor timing differences, not a sign error.
- Replay-entry lag: famA 9 trades > 60 min, 4 > 120 min (2 MET-FUT weekend entries, 1 MES weekend, 1 ZC ROLL). But 113/563 famA
  trades (20%) were CLOSED LIVE before the replay's first 1h bar had even completed (30 closed before it started) -> for 1 in 5
  trades the replay is a later, different trade (sub-hour US trades). See §3 for the contrasts without them.
- APAC opening bars: 99.6% zero-volume (as P1 said) but not flat; no famA APAC replay entry lands on an opening bar.

## 3. Alternative specifications (alt_specs.py -> alt_specs.log; reuses F4's simulate() verbatim via exec of f4_replay.py head)
Main spec sanity (S0) = F4 exactly. Cluster = F1 union cluster unless stated; BH over the 10 family-A contrasts.
| spec | n | max abs diff (policy) | min q_BH | contrast with CI clear of 0 |
|---|---|---|---|---|
| S0 main | 563 | 0.155 NO_BREAKEVEN | 0.464 | BASE+SIGREV -0.077 [-0.159,-0.003] |
| S0d day clusters (21) | 563 | 0.155 | 0.664 | none |
| S1 drop 113 closed-live-before-bar0-end | 450 | 0.159 | 0.958 | none (replica corr 0.70) |
| S3 non-US | 327 | 0.274 NO_BREAKEVEN [-0.601,+0.022] | 0.242 | STOPx0.5 +0.130 [+0.003,+0.266]; BASE+SIGREV -0.083 |
| S3u US | 236 | 0.106 | (0.000 NO_EOD = tie artefact: diffs all <= 0, -0.020) | - |
| S4 entrydec stops only | 384 | 0.120 | 0.272 | BASE+SIGREV -0.105 [-0.208,-0.012] |
| S5 drop native-ccy-as-USD | 516 | 0.149 | 0.424 | BASE+SIGREV -0.078 |
| S6 entry lag <= 60 min | 554 | 0.168 NO_BREAKEVEN | 0.478 | BASE+SIGREV -0.078 |
| S7 path-dedup (388 paths) | 388 | 0.256 SIGREV_ONLY; NO_BREAKEVEN -0.209 [-0.419,-0.007] | 0.346 | NO_BREAKEVEN |
| S8 stocks only (ex-futures) | 497 | 0.132 | **0.008** | **STOPx0.75 +0.078 [+0.031,+0.126] q 0.008**; STOPx0.5 +0.105 [+0.013,+0.204] q 0.136 |
| F* flat 0.25% RT fee feeding BE trigger + BE stop | 563 | **0.235 NO_BREAKEVEN [-0.465,-0.018]** | **0.036** | **NO_FRIDAY -0.086 [-0.176,-0.022] q 0.036**; BASE+SIGREV q 0.068; NO_CALENDAR q 0.100; NO_BREAKEVEN q 0.100 |
| F* venue-median fee feeding BE | 563 | 0.172 NO_BREAKEVEN | 0.308 | BASE+SIGREV |
| R SIGREV opposing score <= -15 / -25 / -40 | 563 | SIGREV_ONLY **+0.264** [-0.25,+0.77] / +0.218 / +0.130 | (2-test BH) | BASE+SIGREV -0.038 [-0.074,-0.005] (thr15) |
| X NO_TARGET / NO_TIME / BE_NO_TRAIL / NO_TGT_NO_CAL / TRAILx2 | 563 | 0.147 NO_TGT_NO_CAL | 0.104 | NO_TIME +0.026 [+0.003,+0.053] |
- Why F* matters: F4's BE trigger (max(base, min(1.2*fee,2.0))) and BE stop level (+fee) are fed by the RECORDED per-trade fee
  (median 0.27%, p90 1.40%, max 10.6%; EU/UK BE stop sits at 0.83x the trigger). F4's "net at 0.25% RT" deducts 0.25% from a replay
  whose BE mechanics still use recorded fees. Feeding the same 0.25% into the BE logic (internally consistent 0.25%-cost world):
  BASE gross +0.036 [-0.175,+0.251], net025 -0.214; best STOPx0.5 net025 -0.207 [-0.387,-0.015]; NO_FRIDAY and three more contrasts
  pass BH q<=0.10 -- all NEGATIVE (the live Friday/BE rules slightly beat their removal), so nothing is rescued.
- 15 famA trades have fee >= BE trigger (arming jumps the stop above the arm level): 5 native-ccy, 10 static-fx. atr_live_pct NaN in
  famA: 0 (no silent no-trail fallback). Futures: only 1 open gap > 1.5% inside the BASE holding windows of the 66 famA futures
  trades (roll artefacts negligible); the 4 live ROLL trades replay as small gains.
- Net-negative check: every point estimate in every spec above is < 0 at recorded fees and at 0.25% RT for the pooled sample.
  CIs: at recorded fees all upper bounds < 0 in the MAIN spec, but NOT for the thresholded SIGREV_ONLY (net_rec upper +0.175 /
  +0.131 / +0.086 at thr 15/25/40, points -0.41/-0.46/-0.55); at 0.25% RT SIGREV_ONLY's upper bound is +0.171 (main spec), and with day clusters
  NO_FRIDAY (+0.006) and STOPx1.5 (+0.006) also reach 0. In the US-only subsets some POINT estimates are >= 0 at 0.25% RT
  (S2u = S1 US: NO_BREAKEVEN +0.037, SIGREV_ONLY +0.236; S3u: SIGREV_ONLY +0.012) -- note S1/S2u condition on live holding time
  (post-entry information), so their absolute levels are biased upward; only their contrasts are informative.
- Multiplicity caveat on my own search: ~12 specs x 10 contrasts. The S8 q 0.008 is within one post-hoc subset; across ~12 specs a
  crude x12 Bonferroni puts it near 0.1. Treat the BH survivors as "the 'no contrast survives BH' statement is spec-fragile", not as
  discoveries. Magnitudes stay <= 0.27 pp, far below the ~0.68 pp (recorded fees) / ~0.29 pp (0.25% RT) needed to break even.

## 4. Resolution check: 5m vs 1h on the same trades (res5m_check.py -> res5m_check.log)
- Data: the bot's own 5m frames (OHLCV/live_snapshot/5m, the ONLY 5m data inside the window, 05-18 13:30 -> 05-22 19:50 UTC),
  spliced with 1h bars after the 5m end; KLAC/CRWD/HON scaled by the P1 ours/bot factors. Sample: the 81 famA US trades entered in
  that week (39 symbols, 37 union clusters). Same simulate(), same policies.
- Fidelity improves at 5m: replay entry lag median 30 -> 3 min; corr(BASE, DB ret_gross) 0.574 -> 0.689; median |replay - DB|
  0.63 -> 0.33 pp. BASE gross: DB +0.255, 1h +0.340, 5m +0.312 (a rising week; BASE itself is net-positive at 0.25% here).
- Contrasts (policy - BASE), 1h -> 5m: STOPx0.5 -0.209 -> **-0.411 [-0.683,-0.166]**; NO_BREAKEVEN -0.090 -> +0.140 [-0.33,+0.70];
  STOPx2 +0.056 -> +0.183 [-0.06,+0.46]; STOPx1.5 +0.034 -> +0.124; NO_FRIDAY -0.019 -> +0.065 (diff-of-diffs +0.084 [0.000,+0.249]);
  BASE+SIGREV -0.147 -> -0.093; SIGREV_ONLY -0.171 -> -0.062. Diff-of-diff CIs mostly include 0 (37 clusters, one week).
- Reading (corrected after review): on these 81 trades the 1h replay ALREADY gives STOPx0.5 -0.209 (> 0.16, subset noise), and the
  resolution effect itself (diff-of-diffs 5m - 1h) includes 0 for every policy (STOPx0.5 -0.202 [-0.488,+0.091]; NO_FRIDAY borderline
  +0.084 [0.000,+0.249]). Supported: replica fidelity improves at 5m (corr 0.57 -> 0.69, median |diff| 0.63 -> 0.33 pp). NOT
  established: a systematic resolution bias in the contrasts (one week, 37 clusters). Not used as a counterexample to "<= 0.16 pp".

## 5. Repo
- `git -C <repo> status --porcelain` -> empty (checked after all runs).

## 6. Verdict: WEAKENED (directionally right, numerically overstated / spec-fragile)
- Reproduced exactly (byte-identical logs/CSVs). Inputs pass the integrity checks: no duplicates, UTC bar-start alignment confirmed by
  price containment, regular-session bars, no NaN-ATR fallback, roll gaps negligible inside holding windows. One DB issue found
  (stale EU entry prices in DB ret_gross) does not touch the replay.
- Holds: within the bot's exit family no variant rescues the pooled trades. Gross ~0 under every variant and spec; every pooled point
  estimate is net-negative at recorded fees and at 0.25% RT (CIs exclude 0 at recorded fees in the main spec, not for thresholded
  SIGREV_ONLY; at 0.25% RT not for SIGREV_ONLY).
- Overstated:
  1. "at most 0.16 pp" is a point estimate of the main 1h spec; its CIs already reach -0.37/+0.42. POOLED (n=563) reasonable specs
     exceed it: consistent 0.25% fee in the BE logic NO_BREAKEVEN -0.235 [-0.465,-0.018]; path-dedup (388 paths) NO_BREAKEVEN -0.209
     [-0.419,-0.007]; SIGREV_ONLY with a 15/25-point opposing-score threshold +0.264 [-0.25,+0.77] / +0.218 [-0.30,+0.72].
     Secondary (subset, noisier): non-US NO_BREAKEVEN -0.274. The thresholded SIGREV_ONLY gain comes from fewer reversal exits ->
     longer holds, i.e. it moves toward F4's family-B fixed hold (the drift F4's placebos attribute to beta), not evidence that
     reversals carry edge; its net stays negative at both cost levels.
  2. "no contrast survives BH" holds only in the main spec: consistent 0.25% fee in the BE logic -> NO_FRIDAY -0.086 [-0.176,-0.022]
     q 0.036 (+3 more at q <= 0.10, all negative = live rules better); stocks only -> STOPx0.75 +0.078 [+0.031,+0.126] q 0.008 (post-hoc
     subset; ~0.1 after a crude x12 spec correction). Survivors are small and do not rescue anything.
  3. "every variant stays net-negative" is a point-estimate statement: at 0.25% RT SIGREV_ONLY's CI reaches +0.17 (day clusters:
     NO_FRIDAY, STOPx1.5 also reach 0); at recorded fees thresholded SIGREV_ONLY reaches +0.09..+0.18; US-only subsets have positive
     point estimates for some variants.
  4. The headline "No exit-rule change rescues the trades" needs "within the bot's exit family": F4's own family B (fixed 5/10-session
     holds) is net-positive per trade in-sample (H5 +0.96 [+0.14,+1.77], H10 +2.67 [+1.57,+3.83] at 0.25% RT) -- F4 attributes that
     to drift via placebos; this replay does not test that attribution.
  5. Survivorship (surv_check.py -> surv_check.log): family A = the 563 signal-window trades (entries 04-28..05-22, DB gross -0.004
     [-0.263,+0.279], net -0.637, -6,349 USD). The 328 excluded early-window trades (entries 04-15..05-05, no stop info) are worse
     gross (DB -0.303 [-0.856,+0.181], net -0.578, -1,765 USD, EU 144 / US 128) and are untested by the exit replay.
Status: COMPLETE.
