# verify F3_signals — "code facts that limit this analysis" (components JSON; SKIP = first failing check; check order)

Verifier lens: code-reading + re-execution. 2026-10-22 ~23:00 local. Repo HEAD 39e8faf (read-only).
Work dir: `recon/work/verify/F3_signals/limits_code/`. Python: `"C:/Users/user/anaconda3/envs/tradebot/python.exe" -B <script>`
with `PYTHONIOENCODING=utf-8`, run from that folder. DB opened only as `file:...trading.db?mode=ro`. No repo imports.

## Verdict: WEAKENED (core facts reproduced; two parts overstated)

## What I ran
1. `peek3.py` (copied unchanged from work/F3_signals) -> `peek3.log`. Reproduces F3's key list on the id % 5000 = 0 sample.
2. `keys_full.py` -> `keys_full.log`. Alternative specification: ALL 761,564 rows via SQLite json_each, plus the other signals columns.
3. `decisions_cols.py` -> `decisions_cols.log`. What SKIP/ENTRY rows carry (details, signal_score, signal_quality); multi-reason check.
4. `skip_order_test.py` -> `skip_order_test.log`, `skip_order_by_check.csv`. All 3,647,641 SKIPs, merge_asof to the same symbol's
   latest signals row <= 20 min before (99.2% matched; median lag 5-30 s), reason -> emitting code stage, share passing the
   gate (GOOD+ and |score| >= 45; MAX 40). Tests the check ORDER empirically.
5. `one_skip_per_eval.py` -> `one_skip_per_eval.log`. LAG() gaps between consecutive SKIPs of the same (portfolio, symbol);
   SKIP vs ENTRY co-occurrence; per (UTC day, portfolio) SKIP counts.
6. `no_decision_vs_pause.py` -> `no_decision_vs_pause.log`. Where F3's `no_decision` portfolio-hours fall.
7. `enter_failed_vs_log.py`, `vix_window.py`, `vix_from_reasons.py` (+ grep of the only readable repo log `logs/paper_trader_v4.log`;
   rotated `.1/.2/.3` are "Permission denied", i.e. not readable here).

## Part 1 — components JSON holds no sub-scores: CONFIRMED (fact); "no decomposition possible": OVERSTATED
- Full-table scan: every one of the 761,564 rows has an object with exactly these keys: efficiency_ratio, atr, **shares**,
  regime_ok, sector_regime_ok, momentum_ok, momentum_bars_count, volume_mult, con/hybrid/smart/carver/max_ok, portfolio_flags
  (100% of rows) and signal_price (732,304 rows; absent before 2026-04-29T18:08, i.e. before commit 9977295 was deployed).
  0 nested objects/arrays. The claim's list omits `shares` (scanner placeholder sizing) — minor.
- Code path: `scanner.py:116-143` `_build_signal_dict_from_obj` copies only score/direction/entry_quality/price/stop/target/rr
  from the scorer's TradingSignal; `signal_obj.components` (trend, momentum, volatility, volume, reversion, ER*100,
  kama_contribution, macro — `unified_scorer.py:754-764`) is dropped. `state_manager.py:1193-1259` routes the remaining dict keys
  into `components`. The production batch path (`scanner.py:649-757`) adds efficiency_ratio, atr, price, shares;
  `_build_portfolio_flags` (`scanner.py:841-1124`) adds the flags.
- Nothing else in `signals` carries scorer internals: `confidence` == min(1, |score|/100) on 100% of rows (0 mismatches; derived
  in `state_manager.py:1217-1223` because the dict has no confidence, so the scorer's real confidence that drives entry_quality is
  not logged), `recommendation` is re-derived from score, `notes` and `trade_result` are NULL everywhere.
- `decisions`: SKIP rows have details, signal_score and signal_quality NULL on all 3,647,641 rows; ENTRY details carry
  score/quality only.
- **But decomposition IS possible by recomputation.** The scorer is pure and deterministic in (df, symbol). S1_rescore
  reproduced the bot's logged live score exactly (|diff| = 0.0) on 124 of 140 price-matched cached frames and ran a
  6-component IC decomposition (notes/S1_rescore.md TL;DR item 5 and Results A/B). Correct wording: "not possible from the
  logged live rows; possible by re-scoring, with fidelity caveats (live scored a forming bar, S2; futures/CFD frames not
  verified end-to-end)".

## Part 2a — "a SKIP records only the first failing check": CONFIRMED, with silent paths
- Code: every check returns on first failure (`entry_pipeline.py:342-484, 490-518`, `entry_filters.py:546-624, 761-1204`);
  `paper_trader_v4.py:1887-2047` logs exactly one SKIP per (signal, portfolio) evaluation, with `decision.reason` or
  `last_reject_reason`.
- Data: across 3,645,921 consecutive same-(portfolio, symbol) SKIP pairs, the minimum gap is 77.3 s (a short cycle on 04-29);
  0 gaps < 60 s. 0 SKIPs within +/-60 s of an ENTRY for the same (portfolio, symbol). All 159 reason patterns are single-check
  messages (the " | " inside Sector reasons is that check's own detail).
- Silent paths (other code paths, not in the claim):
  1. **Paused portfolios log nothing** (`paper_trader_v4.py:1889-1891`; auto-pause on emergency halt at 2169-2193). SKIP counts
     per (day, portfolio) fall to 0 for CARVER 05-22..27 and MAX 05-12 and 05-23..27, and drop sharply for CON 05-18, SMART 05-15,
     CARVER 05-12/13/21, MAX 05-11/13. F3's uninvestigated `no_decision` bucket (20,279 portfolio-hours) sits on exactly these
     portfolio-days (CARVER 05-12/13/21/22/25-27, MAX 05-12/13/26/27, CON 05-18, SMART 05-15). Emergency-halt SKIPs: HYBRID 05-05,
     CARVER 05-06..05-21, CON 05-18 04:14, MAX 05-22 19:43.
  2. Exceptions inside a filter are logged only as errors (`paper_trader_v4.py:2049-2056`).
  3. "ENTER_FAILED (sizing/validation)" (30,268 rows) does NOT name the failing check: `enter_position` returns False without
     setting `last_reject_reason` for max_risk_at_stop, min_profit_fee_ratio, min position value, cash-after-adjustment and lot
     rounding (`entry_pipeline.py:1033-1134`). In the only readable log slice (05-21 ~19:15 UTC to 05-26), there are 1,326
     INFO lines "risk at stop ... exceeds 5.0% of equity" against 2,333 ENTER_FAILED DB rows (05-24: 540 vs 549; 05-26: 6 vs 6).
     So, at least there, ENTER_FAILED is mostly the 5%-equity risk gate (futures), which F3 grouped as "(d) operational".

## Part 2b — "portfolio-state checks run before quality checks": PARTLY TRUE (overgeneralised)
- Code order: I/O stage (circuit breaker/heat, cooling, daily loss, emergency halt, market closed / no live price / EOD,
  cooldown, correlation, VIX panic, cash) -> sector, calendar -> core `_common_entry_checks`: **quality -> score** -> neutral ->
  existing position -> **position limits** -> commission -> auto-blacklist -> **daily entry limit** -> excluded -> R:R -> ER
  (choppy) -> regime-ETF / **sector concentration / leveraged count** -> A2/A3 -> `enter_position` (**futures sizing=0**,
  **risk at stop**, cash adjustment). The bold portfolio-state checks run AFTER quality/score.
- Empirical (`skip_order_test.log`, share of SKIPs whose own signal passes the gate):
  - base-I/O SKIPs 30.6% overall (heat 32.0%, daily loss 34.2%, cash 31.1%, correlation 34.2%, cooling 31.0%);
  - sector/calendar 36.4%;
  - every post-quality check ~100%: position limits (12,111) 100%, commission (71,164) 100%, DAILY_LIMIT 99.7%, R:R 100%,
    choppy 100%, enter_position (52,542, incl. Futures sizing=0 and ENTER_FAILED) 100%;
  - Quality SKIPs 0% quality-ok; Score SKIPs 100% quality-ok and 0% score-ok (quality is checked before score).
  This reproduces the code order exactly.
- Size: about 2.71M portfolio-state SKIPs precede the quality check, against about 35.5K portfolio-state-like SKIPs after it
  (position limits 12,249, DAILY_LIMIT 396, Futures sizing 22,832, CARVER sizing 2) plus 30,268 ENTER_FAILED: about 1.3-2.4%.
  Directionally right, not universal. F3's own "(c) portfolio state" group includes "max positions" and "futures sizing",
  which are post-quality (they never mask quality).
- "Already have position" (core, post-quality) never fires (0 rows): `scanner.check_correlation` (`scanner.py:402-462`) does not
  exclude the candidate symbol, so 40,140 of 523,625 correlation SKIPs are "High correlation with <same symbol>", i.e. holding is
  recorded as a pre-quality correlation skip.
- Conditioning on logged score is valid: the VIX score penalty (VIX >= 25) never applied (VIX 16.5-20.0 printed in 4,738 MAX
  R:R reasons; 0 Score SKIPs carry "VIX penalty"). MAX's stock threshold is 40 (`config.yaml` max.entry.stock.min_score), so
  F3's uniform |score| >= 45 gate is slightly stricter than MAX's own.

## Bottom line for F3
The practical rule F3 drew (compare outcomes only after conditioning on score and quality) is right and was applied.
Corrections: (1) say "not decomposable from the logged rows; S1 re-scored and decomposed"; (2) say "the I/O-stage
portfolio-state checks (heat, daily loss, cash, correlation, cooling, halt) precede quality; position limits, daily entry limit
and sizing/risk-at-stop come after it"; (3) `no_decision` = paused portfolios logging nothing; (4) ENTER_FAILED hides the
5%-equity risk-at-stop gate (at least in the last week).

## Side checks
- The only production writer to `db.signals` is `state_manager.save_signals` (called only from `scanner.py:830`; grep over all
  *.py). No other path could have stored the sub-scores.
- The "15 numeric feature tests, one hit" evidence was read (not re-run) in `work/F3_signals/f3_ic.log` §G, lines 136-160. It shows
  5 numeric features x 3 horizons; the only CI that excludes 0 is ER at 3d, +0.058 [0.018, 0.095]. That matches the claim.

## Repo hygiene
`git -C "C:/Users/user/OneDrive/Dokumente/13_Claude.ai/Personal/Tradebot" status --porcelain` gave empty output
(exit 0) at about 23:20 local. No repo file was written. The DB was opened only `?mode=ro`. The rotated logs were not readable,
and their read was refused, so nothing was hydrated.
