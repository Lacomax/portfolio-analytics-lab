# verify_S1_rescore_us_di — adversarial data-integrity check of the S1 US-stock claim (us5m + us1h)

Claim under test (S1_rescore): US stocks show the same null. 5m live timeframe (~55 sessions): pooled IC 1b -0.039,
24b +0.012, 1d -0.048 [-0.110,+0.010]; R45 net -0.22% (1b), -0.54% (1d). 1h over 2y (approximation): pooled IC +0.003 (1b)
.. -0.049 (20d), all CIs include 0, BH 0/48; R45 net -0.19% [-0.22,-0.17] (1b).

Work dir: recon/work/verify/S1_rescore/us_di/ (copies of S1 score_grid.py / analyze.py / summarize.py; ONLY the output
paths changed: OUT/SC/RES -> this dir; SC/RES overridable by env S1V_SC / S1V_RES). Python: tradebot env, -B, 4 workers.

## Log
- 23:29 copied scripts (md5 identical before patch; diff after patch = path lines only).
- 23:31 started full re-score: `cd us_di && tradebot-python -B score_grid.py us5m --workers 4` -> us_di/scores/us5m/, log run_us5m.log.
- Raw-data checks (us_di/di_raw.py us5m|us1h -> results/di_raw_<exp>.csv, logs di_raw_<exp>.log):
  * 5m: 113 files, tz UTC, 0 duplicate timestamps, 0 NaN rows, 0 pre/post-market bars, all 60 sessions 2026-07-30..10-22,
    modal 78 bars/day for 111 files (BRK-A 42, CTEV 53 = illiquid with holes). LAST SESSION 10-22 IS PARTIAL (download at
    ~14:55 NY; last bar 14:50, 65 bars). Jumps > 20% (MRNA +62% 08-19, HUBS -30%, TTD -30%, SNOW, NUAI) are real overnight
    gaps, confirmed against 1d raw (MRNA 1d open 116 vs prior close 63). No split artefacts.
  * 1h: 113 files, tz UTC, 0 dups, 0 NaN, 0 extended-hours bars, 7 bars/day modal for all, first bar 2023-11-24 (4 recent
    listings/renames start later: NUAI 2025-08, BMNR 2025-06, CTEV 2025-02, XYZ 2025-01), last session 10-22 partial (13:30).
- Scored-row checks on S1's ORIGINAL outputs (us_di/di_scored.py -> logs di_scored_<exp>.log):
  * us5m: 39,896 rows, 0 dup (symbol,ts); ts == raw.index[raw_i] and price == raw close[raw_i] for 39,896/39,896;
    f_1b and f_1d recomputed independently from raw: 0 mismatches. Decisions 2026-08-06 13:30 -> 10-22 18:35 UTC,
    55 sessions (incl. the partial 10-22). 6-7 decisions per symbol-session; times 09:30..15:30 NY on a 30-min lattice.
    Grid misalignment only for CTEV (210 rows), BRK-A (174), WIT (11): 395 rows (1.0%) sit at clock times no other name
    shares (holes shift the rank-based key) -> harmless for pooled IC, tiny contamination of CS-IC cross-sections.
    Forward windows spanning a hole/half-day: 1b 132, 4b 288, 24b 453, 1d 440 rows of 39,896 (<= 1.1%). Exit on the
    final partial bar: 1 row (1d).
  * us1h: 106,345 rows, 0 dup; ts/price/f_1b/f_1d: 0 mismatches. Decisions 2024-01-03 -> 2026-10-22 = 699 sessions
    (~2.8 years, not "2 years" as labelled). 1-2 decisions per symbol-session; 7 slots equally used. 1d windows over
    half-days: 981 rows (0.9%). Grid aligned (2 keys with >1 timestamp).
- Live trade mix (data/exports/trades.parquet): us_stock 341 trades / 79 symbols (largest by count; european 337),
  gross -593, net -1,436 USD; timeframe_reg 5m = 341 trades. "Largest live group" holds, narrowly, by trade count.

## Re-execution (exact reproduction)
- us5m FULL re-score from scratch (score_grid.py us5m --workers 4, 413 s; run_us5m.log): cmp_scores.py us5m -> 113/113 files
  identical to S1's, 39,896 rows, max |diff| = 0.0 on score + all components/stop/target/rr, 0 categorical mismatches.
- analyze.py us5m + summarize.py us5m on MY scores -> results/us5m_summary.txt is BYTE-IDENTICAL to S1's (diff empty;
  us5m_ic/rule/cs_ic/decile csv identical). Claim numbers reproduced: IC 1b -0.039 [-0.068,-0.011], 24b +0.012
  [-0.021,+0.045], 1d -0.048 [-0.110,+0.010]; R45 net 1b -0.22% [-0.24,-0.20], 1d -0.54% [-0.91,-0.14].
- us1h: re-scored the first 10 tasks (score_grid.py us1h --limit 10; AAPL..ARM, 9,667 rows): 10/10 files bit-identical.
  analyze/summarize us1h on S1's scores (S1V_SC=<S1 scores>, S1V_RES=us_di/results_us1h_origscores) -> summary byte-identical.
  Claim numbers reproduced: IC 1b +0.003 [-0.014,+0.020] .. 20d -0.049 [-0.161,+0.061], all 8 CIs include 0, BH 0/48,
  R45 net 1b -0.19% [-0.22,-0.17].

## Alternative specifications (verifier analyze.py copy with env-var switches; run_variants.sh; key_cells.py)
us5m (claim cells IC 1b / 24b / 1d ; R45 net 1b / 1d):
- BASE           -0.039 / +0.012 / -0.048 [-0.110,+0.010] ; -0.22% / -0.54%   BH 6/48
- A drop CTEV,BRK-A,WIT + partial 10-22 session + hole-spanning windows (38,533 rows):
                 -0.041 [-0.074,-0.014] / +0.010 / -0.050 [-0.111,+0.009] ; -0.22% / -0.55%   BH 7/48
- B ISO-week blocks (12 blocks only; too few for a reliable bootstrap): -0.039 [-0.058,-0.026] / +0.012 / -0.048 [-0.105,+0.009]
- C entry at signal close[i] instead of open[i+1]: -0.046 [-0.074,-0.018] / +0.010 / -0.048 ; -0.22% / -0.54%
us1h (IC 1b .. 20d; R45 net 1b; BH):
- A drop CTEV,BRK-A,WIT + partial session + strict lattice (also drops windows crossing half-days; 44,355 fwd cells NaN):
  1b +0.003, 1d -0.005, 10d +0.002 [-0.075,+0.084], 20d +0.017 [-0.106,+0.150]; net 1b -0.19%; BH 0/48
- S drop late listings NUAI,BMNR,CTEV,XYZ (survivorship-ish): 1b +0.003 .. 20d -0.048 [-0.160,+0.064]; net -0.19%; BH 0/48
- M monthly blocks (34): all IC CIs still include 0; net 1b -0.19% [-0.21,-0.17]; BH 0/48
=> No quoted number moves materially under any data-integrity variant.

## Omitted cells / wording
- 5m 1b is NOT a null: IC -0.039 with CI excluding 0 and BH-significant (6/48 cells, all 1b; CS-IC 1b -0.030 [-0.050,-0.009]);
  robust to A/B/C. It is short-term reversal (anti-predictive), untradeable (break-even IC ~0.38 at 0.20% RT).
- "1h over 2 years" = decisions 2024-01-03 -> 2026-10-22 (~2.8 y, 699 sessions).
- us1h R45-LONG 10d (in S1's summary, not in the claim): gross +2.28% [+0.52,+3.99], net +2.08% [+0.43,+4.01] (48 weekly
  blocks); robust to A (+2.45% net), S (+2.08%), M (+2.08% [+0.12,+4.12]). Excess vs same-key cross-section mean
  (long_excess_us1h.py): +1.26% [+0.36,+2.08] weekly / [+0.25,+2.32] monthly; shorts excess -0.22% (n.s.).
  BUT (long10d_concentration.py): median excess -0.23%, hit rate 0.49; 53% of the summed excess from 5 names (RGTI 21%,
  QBTS 12%, IONQ 11%, SMCI 9%, CLSK 9%) = ex-post-hot speculative names in a 2026-curated universe; leave-top-5-out
  +0.50% [-0.23,+1.18], leave-top-10-out +0.08% [-0.75,+0.81]. Same cell on 10y DAILY bars (S1 daily_r45_excess.csv,
  us_stock long 10d): +0.10% [-0.14,+0.38]. At the live 5m timescale the 10d long cell is -2.94% (5 blocks).
  => right-tail/selection effect, survivorship-prone, not score skill; but the claim should not call 1h "all null" unqualified.
- 1d decile spread (us1h) gross +0.19% [+0.01,+0.36] p=0.034, net of turnover -0.12% (one cell of many).
- R45 "net" = gross (~0) minus the assumed 0.20% RT: the net magnitudes are the cost model, not measured (cost lens not checked here).

## Grid-phase sensitivity (phase_check.py; S1 keeps keys[::m] = offset 0 only)
- us5m 1d (m=7 phases): IC -0.088 .. +0.038 (mean -0.028; 2/7 CIs exclude 0, both negative); R45 net 1d -0.65% .. -0.06%
  (mean -0.35%; net CI upper < 0 in only 3/7 phases; S1's phase: -0.54% [-0.92,-0.18]). 24b (m=2): IC +0.012 / -0.012,
  net -0.18 / -0.17% (both exclude 0). => the quoted "-0.54% (1d)" is phase-dependent; phase mean about -0.35%.
- us1h: 1d (m=2) IC -0.024..-0.004, no CI excl. 0; 5d (m=7) -0.030..+0.035, none; 20d (m=28) -0.153..+0.078 (mean -0.024),
  4/28 CIs exclude 0, R45 net 20d -3.37..+2.37%. 1b/4b have m=1 (phase-free).
- Labels: the 7 ADRs (BBD, GRAB, HDB, IBN, INFY, VALE, WIT) are us_stock in universe AND reproduce live's logged score
  exactly in S1 e2e_check_5m.csv (absdiff 0.0; MELI no live match) -> dispatch label verified.
- Other S1 verifiers (verify_S1_rescore_di / _stats / _r45net_di): WEAKENED for wording; one found S1's daily 10d net
  exclusion is a grid-phase artefact (Monday-only phase) -- same mechanism seen here at us5m 1d. No analyze.py bug reported.

## VERDICT (verifier, data-integrity lens): WEAKENED (reran = true)
- Every quoted number reproduces exactly (us5m re-scored from scratch bit-identical, summary byte-identical; us1h 10-file
  re-score bit-identical, analysis byte-identical). No data defect: no dups, UTC bar-start index, no extended-hours bars,
  ts/price/forward-return alignment verified independently (0 mismatches), jumps are real events, holes/partial last
  session <= 1.1% of rows; variants A/B/C (5m) and A/S/M (1h) do not move any quoted number materially.
- Overstated: (1) 5m 1b is not a null but a significant reversal (IC -0.039 [-0.068,-0.011], BH 6/48, robust);
  (2) 1h covers ~2.8 y (2024-01-03..2026-10-22, 699 sessions); (3) 5m 1d R45 net -0.54% is one of 7 grid phases (range
  -0.06..-0.65%, mean -0.35%; net CI excludes 0 in 3/7); (4) the 1h run has an omitted positive cell: R45-long 10d net
  +2.08% [+0.43,+4.01], excess vs cross-section +1.26% [+0.36,+2.08] -- but median excess -0.23%, hit rate 0.49, 53% of it
  from RGTI/QBTS/IONQ/SMCI/CLSK, leave-top-5-out +0.50% [-0.23,+1.18], 10y daily same cell +0.10% [-0.14,+0.38]:
  right-tail/selection effect (survivorship = hypothesis, add-dates not checked), not score skill.
- Direction of the claim (no monetisable edge for US stocks as the score is used) survives.
- Repo check: git -C <repo> status --porcelain -> 0 lines, exit 0 (clean).
