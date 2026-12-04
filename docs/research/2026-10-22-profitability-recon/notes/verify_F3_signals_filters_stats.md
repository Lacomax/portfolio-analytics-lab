# verify F3_signals — filters claim, statistics lens (filters_stats)

Agent: adversarial verifier, lens = statistics. Started 2026-10-22 ~22:45 local. Status: IN PROGRESS.
Work dir: `recon/work/verify/F3_signals/filters_stats/`.

Claim under test (F3_signals TL;DR 4): "The entry filters did not create an edge. 79% of the classified skips of
gate-passing signals were portfolio-state rationing, and that placebo group cannot be told apart from the ENTERED
signals. The sector SHORT block's raw 'value' is market beta, not selection."

## Step 1 — exact re-run (done)
- Copied `work/F3_signals/f3_filters.py` + `f3_common.py` unchanged into the verify folder.
- Ran from the verify folder: `PYTHONIOENCODING=utf-8 "C:/Users/user/anaconda3/envs/tradebot/python.exe" -B f3_filters.py > f3_filters_rerun.log`
  (inputs read from `work/F3_signals/panel_hourly.parquet`, `skip_hourly.parquet`, exports/trades.parquet, DB positions read-only).
- `diff` against the original `f3_filters.log` (CR stripped): IDENTICAL. All cited numbers reproduce exactly.

## Step 2 — check order (code, read-only)
- `src/paper_trading/entry_pipeline.py:358-484` `check_base_entry_criteria`: heat/circuit breakers -> cooling -> daily loss -> halt
  -> market closed / no live price / EOD -> cooldown -> correlation -> VIX -> cash. THEN `:543` `_io_checks_sector_calendar`
  (sector + calendar, equities only), THEN `:550` core `can_enter_*` (score/quality/choppy/R:R/commission). A SKIP logs only
  the first failing check, so portfolio-state skips MASK the sector gate and the core filters (F3 notes acknowledge this).
- `src/paper_trading/scanner.py:872-881`: `c_sector_regime_ok` = the same `should_trade_with_sector(sym, direction)` call
  the pipeline uses -> usable as a counterfactual "would this signal have passed the sector gate".

## Step 3 — alternative specifications (`vf_alt.py` -> `vf_alt.log`, `vf_alt_tests.csv`)
Command: `PYTHONIOENCODING=utf-8 "C:/Users/user/anaconda3/envs/tradebot/python.exe" -B vf_alt.py > vf_alt.log` (~25 s).
Sanity: variant "o" signed returns equal F3's s_/sx_ columns exactly (max abs diff 0).
Every comparison is a DIFFERENCE (A - B) with a joint day-block bootstrap (B=2000, seed 12345, L = k+1 days as F3) and a
cluster-robust t interval (CR1, clusters = consecutive L-day blocks, t with G-1 df). Modes: pooled; within-day (B reweighted
to A's day mix); within (day x xs_group) cell.

Key results (1d excess unless stated; diff = ENTERED - placebo):
- LONG 1h: diff -0.006 [-0.12,+0.10]; 90% CI inside +/-0.20 -> EQUIVALENT within cost (stronger than "cannot tell apart").
- LONG 4h: +0.05 [-0.21,+0.37]; MDE80 ~0.43.
- LONG 1d: pooled -0.03 [-0.51,+0.39] (CR-t [-0.59,+0.53]); cell -0.05 [-0.46,+0.31]; MDE80 0.54-0.64%. Robust to
  no-winsor / 5-95 / dedup group-mean / disjoint placebo / never-entered symbol-days / "clean" placebo / equities-only /
  symbol-day unit / L=1,2,3,5. Underpowered: cannot exclude a selection benefit of +0.3..0.4% (>= round-trip cost).
- LONG 3d: ENTERED worse in every spec (-0.23..-0.84); cell-matched p 0.006-0.06 (clean placebo -0.67 [-1.26,-0.13]),
  but CR-t with G=6 clusters crosses 0 in most specs. 5d cell -0.64 [-1.14,-0.16] but CR-t G=4 [-1.68,+0.39].
- SHORT 1d (ENTERED n=37, 26 futures, 14 days): -0.67 [-1.63,+0.01] pooled; day -0.76 [-1.68,-0.12] p=0.016;
  cell -0.75 [-1.47,-0.28] p=0.003, CR-t [-1.21,-0.29]. Entered shorts were WORSE than capacity-skipped shorts -> the
  "not distinguishable once split by side" statement fails for shorts in matched specs (direction = anti-edge).
- Signal-quality minus placebo: long 1d -0.13 [-0.54,+0.22] pooled, ~0 matched; short 1d -0.15 [-0.39,+0.08] pooled,
  day -0.25 [-0.43,-0.09] p=0.004, cell -0.14 [-0.44,+0.17]; futures-only both sides ~0. F3's "overlapping CIs" is the
  wrong test, but its conclusion (weak evidence) survives.
- Sector SHORT blocked (shorts only, n=3,183): raw 1d -0.58 = excess -0.10 + group drift -0.49 (83%); 3d -1.46 = -0.38 + -1.08
  (74%); no-winsor 81% / 70%. Decomposition confirmed.
  BUT 96.4% of placebo equity shorts (5,612 of 5,823) would ALSO have failed the sector gate (c_sector_regime_ok False):
  F3's comparator is the same signal type, so "no worse than capacity-skipped shorts" is not a selection test.
  Valid selection test (inside placebo, where the sector check never ran): blocked-type minus allowed-type equity shorts
  1d excess -0.27 [-1.06,+0.61] pooled, -0.03 [-0.74,+0.64] day; allowed n=211 on 13 days; MDE80 ~1.0-1.2% -> uninformative.
- Share of portfolio-state among classified gate-passing skips, by unit: portfolio-hours 0.789 (F3), scan-level decisions
  0.802, per portfolio 0.75-0.85, unique (symbol, bar, outcome) 0.687, symbol-bars where ALL classified skips were
  portfolio-state 0.590.
- CI method: percentile day-block bootstrap is ~25-35% narrower than CR-t at 1d (ENTERED long ex [-0.64,0.28] vs
  [-0.79,0.46]; ENTERED short [-1.81,-0.21] vs [-2.23,+0.44] -> its own significance vanishes).
- Multiplicity: 280 difference tests here; 14 with p<0.05 = exactly the ~14 expected by chance. 10 of the 14 are
  ENTERED-minus-placebo with ENTERED WORSE (anti-edge); the other 4 are signal-quality-minus-placebo SHORT cells with mixed
  sign (1d excess day-matched and 3d raw cell: quality-skipped shorts worse = filter helped; 4h raw pooled/day: the opposite).
  None shows ENTERED better than the placebo.

## Step 4 — follow-ups (`vf_alt2.py` -> `vf_alt2.log`; same data build exec'd from vf_alt.py)
- BINDING-capacity share (portfolio-state skip of a signal that would ALSO pass the masked sector gate [equities],
  ER >= 0.20 and R:R >= 1.2; CON thresholds, commission check not replicated -> upper bound):
  portfolio-hours 40,805 / 90,409 = 0.451 (vs 0.789 first-failing-check); long 0.674 (vs 0.818), short 0.205 (vs 0.758);
  20,648 portfolio-hours were equity shorts the sector gate would have blocked anyway.
  Unique (symbol, bar, outcome): 8,735 / 23,982 = 0.364 (vs 0.687); long 0.601, short 0.138.
- Leave-one-day-out: LONG 1d excess diff pooled -0.03 (LODO range -0.17..+0.09, jackknife SE 0.24); cell -0.05 (-0.18..+0.04).
  LONG 3d: every LODO value negative (pooled -0.84..-0.37; cell -0.70..-0.35). SHORT 1d cell -0.75 (LODO -1.05..-0.39).
- ENTERED shorts: 37 rows, 11 symbols, 19 of them MET-FUT (micro ether) -> the short-side "entered worse" result is
  essentially one instrument; not generalisable either way.
- Proxy validation (`vf_alt3.py`): the "clean" proxy classifies 97.1% of ENTERED longs and 91.9% of ENTERED shorts as
  passing (residual = hour-level flag drift), so the binding-capacity share is credible to within a few points (~45-50% of
  portfolio-hours, ~36-40% of unique rows).

## Verdict: WEAKENED (directionally right, overstated in three places)
1. Numbers reproduce exactly (log diff identical). No specification (12+ variants: winsor none/1-99/5-95, dedup demeaning,
   disjoint / never-entered / clean placebo, equities only, symbol-day unit, L = 1..5, pooled / day- / cell-matched,
   percentile vs CR-t, leave-one-day-out) shows ENTERED better than the placebo -> "no positive filter/selection edge" holds.
2. "79% portfolio-state rationing" = first-failing-check share in portfolio-hours. Unit-dependent (0.59-0.80) and inflated by
   the check order: capacity was the binding constraint in ~45% of portfolio-hours (long 67%, short 21%) / ~36% of unique
   rows; 96% of capacity-skipped equity shorts would have been sector-blocked anyway.
3. "Cannot be told apart": holds for longs, but it is a low-power null at 4h-1d (MDE80 0.43-0.64%; upper 95% bound of the
   1d difference +0.31..+0.39%, i.e. a cost-sized benefit is not excluded). At 1h it is genuinely equivalent (+/-0.12%).
   At 3d ENTERED longs were worse in every spec/LODO (-0.35..-0.84; small-G CR-t crosses 0). Shorts: ENTERED worse by
   ~0.75% at 1d in matched specs (p 0.003-0.016) but 19 of 37 rows are MET-FUT, and the short placebo is 96% sector-masked,
   so the short-side comparison is not a valid placebo test in either direction.
4. Sector SHORT: "raw value is group drift" confirmed (83% at 1d, 74% at 3d; 81%/70% unwinsorized). "Not selection" is not
   shown: F3's comparator (capacity-skipped shorts) is the same signal type; the valid test (allowed vs blocked equity shorts
   inside the placebo) has 211 allowed rows on 13 days, MDE ~1% -> insufficient evidence, not evidence of no selection.
5. Signal-quality vs placebo: "overlapping CIs" is the wrong test; proper difference tests are null except one day-matched
   short cell (-0.25, p=0.004) that disappears when matched on day x market group. F3's "weak evidence" stands.

Repo hygiene: `git -C ".../Personal/Tradebot" status --porcelain` -> empty output, exit 0 (2026-10-22, end of this check).
Files: work/verify/F3_signals/filters_stats/{f3_filters.py, f3_common.py (copies), f3_filters_rerun.log, vf_alt.py, vf_alt.log,
vf_alt_tests.csv, vf_alt2.py, vf_alt2.log, vf_alt3.py, peek_L.py, peek_P.py}.
Status: COMPLETE.
