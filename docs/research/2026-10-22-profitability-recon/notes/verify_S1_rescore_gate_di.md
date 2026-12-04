# verify_S1_rescore_gate_di — adversarial data-integrity check of S1 claim "gate not selective, signals short-lived"

Verifier lens: data-integrity. Started 2026-10-22 ~23:30 local. Timebox ~25 min.
Work dir: recon/work/verify/S1_rescore/gate_di/ (isolated; other verifiers use sibling dirs).
Claim: R45 pass ~31% intraday / ~32% daily; persistence same-dir next grid 48-57% intraday (4-5 bars), ~30% daily (+10bd);
decile turnover 1.1-1.9 legs/period; CFD |score|>=45 share 0.000-0.002 (untradeable under R45); replay score mix matches live
(EU median |score| 36.3 vs 36.0, core45 0.416 vs 0.399).

## Log
- 23:30 copied S1 extra_metrics.py, live_vs_replay.py into gate_di/ as *_orig.py (md5 identical); outputs redirected to gate_di/results.
- 23:33 REPRODUCED (re-executed, not re-read): gate_di/extra_metrics.py {intraday,daily,us5m} and gate_di/live_vs_replay.py
  (copies of S1 scripts, only output dir changed) -> *_r45_persistence.csv and live_vs_replay.csv BYTE-IDENTICAL to S1's.
  cmd: cd work/verify/S1_rescore/gate_di && PY -B extra_metrics.py intraday|daily|us5m ; PY -B live_vs_replay.py
- Integrity: 0 duplicate (symbol,ts) and 0 duplicate (symbol,key) in intraday/daily/us5m scored_with_fwd; daily bars all 00:00 UTC
  (no Mon/Tue key collision); vix_prev never NaN (so extra_metrics' `vix<35` and analyze's `~halt` agree).
- persist_checks.py (gate_di/persist_{intraday,daily,us5m}.log): pooled R45 pass intraday 0.307 (ex-CFD 0.328), daily 0.318
  (ex-CFD 0.328), us5m 0.175. Next-grid gap: median 4-5 bars intraday but 27% of Asia next rows are 8-9 bars later and EU 13%
  6 bars (weekends; calendar keys); median 20-28 h, p90 73-96 h. Persistence restricted to exact next slot (dk==g): asian 0.576,
  european 0.578, futures 0.493 (vs 0.526/0.573/0.480) -> range 0.49-0.58, claim holds. 1-bar gap (rare) ~0.74-0.75.
  Daily: 71% of next rows exactly 10 bars, 14% 9, ~7% 18-20; exact-step persistence 0.29-0.315 -> ~30% holds.
  Decay by lag (grid rows): intraday 0.53-0.57 -> 0.38 -> 0.28 -> 0.22 -> plateau 0.19 (EU) = unconditional same-dir base
  rate (EU long 0.20/short 0.14); daily 0.30 at lag 1 then base rate (~0.18) from lag 2.
  DEFINITION SENSITIVITY: same SIGN at next grid point 0.84-0.89 intraday (0.66-0.71 daily); core45 same dir (ignoring
  rr/er/valid) 0.55-0.64; |s|>=35 same dir 0.63-0.72; opposite-direction R45 flips only 0.5-1.6%. Spearman(score_t, score_t+1)
  0.63-0.72 intraday, 0.38-0.41 daily. Failures of persistence: 82-85% have |score|-pen < 45 at next row, ~50-58% ER < 0.2,
  11-16% fail ONLY on rr/er/valid. => "short-lived" = the 45-threshold state flickers (threshold sits near the bulk of the
  |score| distribution), not direction reversal.
- turnover_checks.py (gate_di/results/<exp>_turnover_checks.csv): my re-derivation reproduces S1 turnover (EU 1b 1.116,
  futures 1.265, asian 1.262; 5d-20d 1.77-1.92). Ranking within names present at BOTH keys lowers it by only 0.02-0.08 legs
  (membership churn not material). Random-shuffle baseline 1.76-1.86: at 1b real turnover (1.06-1.20) is far below random
  (rank persistence real); at >=5d it equals random. Futures/Asia legs are only 3 names (29-31-name cross-sections).
- Daily turnover (turnover_daily.log): 1.51-1.85 legs; NOTE "per period" = per GRID STEP for short horizons: daily 1d/3d/5d
  turnover is measured between cross-sections 10 business days apart (grid every 10th bd; m=ceil(h/g)=1), intraday 1b between
  grid points 4-5 bars apart. So it is not the turnover of a book rebalanced at that horizon (matters for S1's break-even IC at
  daily 1d-5d and intraday 1b, which use it as per-horizon turnover -> those break-even ICs are overstated; not part of this claim).
- persist_ci.py (week blocks intraday / month blocks daily, B=1000): pass intraday ex-CFD 0.328 [0.318,0.339]; persistence
  asian 0.526 [0.512,0.540], european 0.573 [0.556,0.589], futures 0.480 [0.462,0.497]; daily ALL ex-CFD 0.305 [0.291,0.320].
- CFD (cfd_live.py): LIVE log independently confirms: 80,651 CFD scans, max |score| 40.03, share >=45 = 0, quality GOOD 1%;
  0 CFD trades among 892 (trades.parquet) and in trades_legacy. Replay |score|>=45 share 0.0032 intraday / 0.0009 daily (the
  claim's 0.000-0.002 are core45 shares, i.e. |s|>=45 AND EXC/GOOD; immaterial). cfd_scorer has no quality/min_score override.
- lvr_checks.py (results/lvr_checks.csv, lvr_checks.log): replay symbols are a subset of live (EU 144/147: BEZ.L, ROG.SW, SDR.L
  missing; futures 35/43 = micro/full dedupe); restricting live to common symbols changes EU median 36.0->35.7, core45
  0.399->0.398. Replay-window CIs are wide (EU median [33.2,39.9] day-blocks, core45 [0.374,0.456]) and contain every live value
  (EU, futures, Asia, EM, CFD) -> 'match' is not a tight test; replay core45 is above live in all 4 non-CFD groups (+0.017..+0.09).
  BAR-PAIRED (stronger): replay completed-bar score vs live scores logged during the next bar: Spearman EU 0.995 (mean |diff|
  3.0, same sign 98%, agree on |s|>=45 96.6%), futures 0.965-0.975, Asia 0.98, EM 0.94, CFD 0.75-0.83. Live scans DURING the
  forming bar: Spearman 0.92 EU, mean |diff| 14, agree on |s|>=45 85% (forming-bar effect). => replay reproduces live scores
  bar-by-bar, not just distributionally.
- live_gate.py: S1's R45 omits regime/sector filters. LIVE scans: core45 0.304 (EU 0.399, Asia 0.423, fut 0.324, US 0.198);
  adding live c_regime_ok & c_sector_regime_ok (+rr>=1.2): 0.161 of scans (EU 0.182, Asia 0.187, fut 0.196, US 0.098; dedup per
  symbol-bar ALL 0.112). => the live signal-level gate passed ~half the R45 rate (~1 in 5-6 bars, not 1 in 3); still not very
  selective, but "31%" is the rate of the replica without regime/sector filters, not of the live gate. (c_*_ok flags in
  signals are UI flags incl. holdings/cash/max-positions -> not used.)
- live_gate_er.py (like-for-like, same window 04-28..05-27): live core45+rr+ER>=0.2 (= R45-equivalent) EU 0.345, Asia 0.393,
  futures 0.259 vs replica R45 in window EU 0.353, Asia 0.403, futures 0.286 (replica matches live R45-equivalent). Adding live
  regime_ok & sector_regime_ok: EU 0.162, Asia 0.180, futures 0.172, EM 0.137; all 4h/1h groups 0.149 vs replica R45 0.323
  -> the live signal-level gate passed ~46% of the R45 rate (~1 bar in 6-7), still unselective but not "1 in 3".
- Repo: git -C <repo> status --porcelain -> empty (clean), exit 0.

## Verdict: WEAKENED (all numbers reproduced byte-identically; two interpretations overstated)
Corrected claim:
1. R45 (signal-level replica, no regime/sector filters) passes 30.7% of intraday grid decisions (32.8% ex-CFD) and 31.8% of
   daily; the live gate including the omitted regime/sector filters passed ~15% of live scans (~half) -> unselective, but 31%
   is the replica's rate, not the live gate's.
2. Same-direction R45 persistence at the next grid point (median 4-5 bars, ~20-28 h) is 48-57% [CIs +/-0.02] intraday and ~30%
   daily (+10 bd), decaying to the unconditional base rate (~0.19) within 3-4 grid steps; but the DIRECTION is stable (same sign
   84-89% intraday, opposite-direction R45 flips 0.5-1.6%): what is short-lived is the |score|>=45 threshold state, not the signal.
3. Decile turnover 1.1-1.3 legs per grid step at the shortest horizon (far below the ~1.8 random baseline) and ~1.8-1.9 (= random)
   at >=5d; "per period" = per grid step for short horizons; futures/Asia legs are 3 names.
4. CFDs: confirmed and strengthened by the live log (80,651 scans, max |score| 40.03, 0 CFD trades of 892); 0.000-0.002 are
   core45 shares (|s|>=45 alone 0.003 replay).
5. Replay vs live: distributional match holds but is a loose test (wide CIs; replay core45 +0.02..+0.09 above live in all 4
   groups); the bar-paired check is stronger: Spearman 0.995 EU, 0.97 futures, 0.98 Asia, 0.94 EM, 0.75-0.83 CFD.
