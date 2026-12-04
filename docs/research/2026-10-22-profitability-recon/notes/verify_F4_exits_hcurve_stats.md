# verify F4_exits: H-curve / timing-placebo claim (lens: statistics)

Verifier agent, 2026-10-22 ~22:55 local. Status: COMPLETE (final verdict in step 5).
Work dir: recon/work/verify/F4_exits/hcurve_stats/ (copies of f4_common.py, f4_prep.py, f4_replay.py, f4_placebo.py; only change:
f4_common.W -> this folder, so every output lands here; originals in ./orig/). Python: tradebot env, -B.

Claim under test: "Longer holds of the same entries earn more only through market and symbol drift; the entry timing is worse
than random. The hypothesis that the signal predicts at horizon H but exits cut trades before H is rejected."

## Step 1. Re-execution (exact reproduction)
Ran from the verify folder (tradebot env, -B): f4_prep.py > f4_prep.log (rebuilds paths.pkl + trade_vol.parquet from OHLCV, 19 s),
f4_replay.py > f4_replay.log (32 s), f4_placebo.py > f4_placebo.log (14 s). All three logs are BYTE-IDENTICAL to F4's originals
(diff empty). So every number in the claim reproduces exactly: H5 +1.21 [+0.39,+2.02], H10 +2.92 [+1.82,+4.08]; holds median 5.7 h,
<1d 74%, <3d 94%, >=5d 2%; symbol placebo H10 +4.15; same-session timing excess H5 -0.33 [-0.44,-0.23], H10 -0.35 [-0.46,-0.23];
+-2 sessions H5 -1.19 [-1.53,-0.87], H10 -1.06 [-1.50,-0.62]; longs vs venue universe H5 -0.03 [-0.88,+0.83], H10 +1.11 [-0.06,+2.29].
The question is whether they are robust / correctly interpreted.

## Step 2. Plan (written before computing anything new)
Suspected issue: the date-matched placebos average over ALL bars of the entry session (or +-2 sessions), including bars BEFORE
the entry. Those pre-entry bars' forward returns contain the run-up that triggered the (trend/momentum-heavy) signal, i.e. the
placebo is conditioned on the signal firing later -> look-ahead bias that makes the trade look worse even with zero timing skill.
Same-session construct: all bars share the exit (close of session s+H), so excess = X*(1/O_entry - mean_b 1/O_b): purely an
entry-price-vs-session-average quantity (explains why it is -0.32..-0.35 at every H).
Tests: (a) split each date-matched placebo into PRE-entry and POST-entry bars; only POST bars are a forward-looking null
(under a martingale, E[excess vs post bars] ~ 0, slightly > 0 with positive drift); (b) measure the pre-entry run-up directly;
(c) whole-window placebo split pre/post the entry; (d) effective N: calendar-time inference (daily series + Newey-West lag H,
non-overlapping-period t) for the H5/H10 contrasts; (e) beta-adjusted H-curve excess (pre-window daily betas) to test
"only market drift"; (f) check that the trade's S_H equals the placebo table's value at the entry bar (construct identity).

## Step 3. PRE/POST split, run-up, calendar-time inference (f4v_split.py -> f4v_split.log, f4v_split.parquet, f4v_split_summary.csv)
Run: cd work/verify/F4_exits/hcurve_stats && "C:/Users/user/anaconda3/envs/tradebot/python.exe" -B f4v_split.py > f4v_split.log (32 s)
- (f) Construct identity holds exactly: trade S_H == symbol-table value at the entry bar for all 891 trades x 4 H (max diff 0).
  Universe-placebo replica == F4 placebo.parquet (max diff 0, n=799).
- Entry position in session: median 29% of the session's bars lie before the entry bar; only 1.2% of entries are the first bar.
- Run-up INTO the entry (direction-signed, union-cl CI): session open -> entry +1.23 [+0.96,+1.54] (US +2.62); prior close ->
  entry +1.74 [+1.41,+2.10]; open of session-2 -> entry +3.84 [+3.34,+4.34]; entry price vs mean of the PRE bar opens of the
  same session +0.93 [+0.73,+1.13]. After entry: mean POST-bar open vs entry +0.09 [-0.04,+0.21]; rest of session S0 +0.10.
- Split of the date-matched symbol placebos (trade minus placebo; entry bar excluded from PRE and POST):
  | H | same-session ALL (F4) | same-session PRE | same-session POST (n=816) | +-2 ALL (F4) | +-2 PRE | +-2 POST |
  | 1 | -0.32 [-0.43,-0.22] | -0.94 [-1.14,-0.74] | +0.09 [-0.04,+0.21] | -0.82 | -1.66 | -0.02 [-0.45,+0.44] |
  | 3 | -0.32 | -0.94 | +0.08 [-0.04,+0.21] | -1.09 | -2.27 | -0.00 [-0.47,+0.57] |
  | 5 | -0.33 [-0.44,-0.23] | -0.96 [-1.16,-0.76] | +0.09 [-0.04,+0.21] | -1.19 [-1.53,-0.87] | -2.31 | -0.17 [-0.68,+0.35] |
  | 10 | -0.35 [-0.46,-0.23] | -1.02 [-1.24,-0.80] | +0.10 [-0.04,+0.23] | -1.06 [-1.50,-0.62] | -2.20 | +0.26 [-0.37,+0.94] |
  Composition-matched (805 trades with both PRE and POST bars): ALL -0.31..-0.33, PRE -0.96..-1.04, POST +0.08..+0.09.
  => The whole negative "timing excess" comes from bars BEFORE the entry, whose forward returns contain the run-up that
  triggered the signal (PRE excess ~= minus the +0.93 pre-bar discount). Against bars AFTER the entry (a forward-looking
  null that does not condition on the signal's own run-up) the excess is ~0 (same session +0.09, CI excludes -0.33).
  So "worse than random" is a look-ahead artifact of the placebo design; the defensible statement is "it entered after the
  move (chased), and forward returns from entry equal those of random later moments" = no timing skill, not negative skill.
- Whole-window placebo split: PRE -0.54/-1.05/-1.39/-1.63, POST -0.20/-0.48/-1.25 [-2.12,-0.42]/-0.64 [-1.48,+0.16] at
  H=1/3/5/10 (not date-matched: calendar-mixed; checked in step 4).
- Calendar-time inference (30 entry dates; date-clustered Newey-West lag H, moving-block bootstrap block H, non-overlapping
  H-date periods with t(P-1)):
  * H-curve S5 +1.21: union-cl [+0.39,+2.02] but date-NW [-0.17,+2.58], MBB [-0.19,+1.93], 6 periods t [-0.97,+2.66] -> NOT
    significant once the shared market path is respected. S10 +2.92: NW [+1.27,+4.56], MBB [+1.54,+4.74], 3 periods t [-3.08,+8.62].
  * same-session ALL excess stays tight under every method (it is an entry-price quantity; exit cancels): H10 NW [-0.42,-0.27].
    Its problem is bias (PRE bars), not variance. POST stays ~0 under every method (H5 NW [-0.03,+0.20]).
- Universe placebo (same venue, same bar; no look-ahead): excluding the traded symbol changes nothing; matching the
  comparison stocks on daily-ATR tercile (same venue, ATR as of the day before entry; median 34 comparison stocks):
  ALL H5 -0.40 [-1.24,+0.41], H10 +0.46 [-0.65,+1.56]; LONGS H5 -0.47 [-1.31,+0.34], H10 +0.44 [-0.67,+1.59] (vs unmatched
  +1.11). Calendar-time for LONGS H10 unmatched: NW [+0.61,+1.61], MBB [+0.68,+1.76], 3 periods +1.08 t-CI [+0.09,+2.07];
  ATR-matched: NW [-0.12,+1.00], MBB [+0.10,+1.09], 3 periods t [-1.39,+2.18].
  => At H<=5 no selection/timing excess (point estimates ~0 or negative, CIs about +-0.85). At H10 the raw longs excess is
  positive, its calendar-time significance depends on the method (step 5), and ~60% of it is a volatility tilt; the matched remainder +0.44 is not
  established. H10 rests on 3 non-overlapping periods.

## Step 4. Calendar vs timing, null simulation (f4v_split2.py -> f4v_split2.log, f4v_split2.parquet; 11 s)
Run: cd work/verify/F4_exits/hcurve_stats && "C:/Users/user/anaconda3/envs/tradebot/python.exe" -B f4v_split2.py > f4v_split2.log
- Raw symbol placebo, POST bars only, widening the date window (trade minus placebo, union-cl CI):
  H5: sc..sc+2 -0.17 [-0.68,+0.35]; sc..sc+5 -0.39 [-1.27,+0.48]; sc..sc+10 -0.19 [-1.17,+0.77]; rest of window -1.25 [-2.12,-0.42].
  H10: +0.26 / +0.31 / +1.13 [+0.22,+2.03] / -0.64 [-1.48,+0.16]. Only the calendar-mixed "rest of window" goes negative.
- Per 10-date period (04-15..04-28 n=330 / 04-29..05-12 n=244 / 05-13..05-22 n=317): S10 +2.03 / +0.87 / +5.41;
  S10 minus raw rest-of-window POST placebo -1.50 / -1.70 / +1.07 -> early entries are compared with bars whose 10-session
  windows contain the late-May rally: a calendar effect, not timing. Same-session POST +0.01 / -0.03 / +0.29; +-2 POST
  -0.11 / -0.04 / +0.88.
- Venue-demeaned (stocks, 799): each bar's forward return minus the same-venue universe mean at that bar (removes the market
  path); timing_dm = (trade - venue) - mean over placebo bars of (symbol - venue). POST rest-of-window: H5 -0.56 [-1.48,+0.30],
  H10 -0.36 [-1.23,+0.47]; POST sc..sc+2: H5 +0.02, H10 +0.23; PRE: H5 -2.59 [-3.49,-1.70], H10 -2.91. Symbol-vs-venue over
  the post-entry window (selection/symbol drift) H10 +1.37 [+0.41,+2.39] (union-cl; not vol-matched).
- Null simulation (driftless random walk, 7 hourly bars/session, hourly vol 0.6%, entry = first bar whose open is >= +0.6%
  above the session open, exit = close of session s+5; 10,599 simulated entries; parameters fixed before running):
  same-session ALL -0.357% (se 0.005), PRE -0.935%, POST +0.007%, own forward +0.063% (se 0.037). F4 empirical: ALL -0.33,
  PRE -0.96, POST +0.09. A zero-skill chase-the-move trigger reproduces the sign and decomposition of F4's "worse than
  random" result (the magnitude match depends on the chosen vol/threshold, the PRE/POST pattern does not).

## Verdict: WEAKENED
Reproduced exactly (all three logs byte-identical). The headline numbers are right; two of the three inferences are overstated.
1. "Entry timing is worse than random" -> REFUTED as worded. The negative date-matched excess (-0.33 same session, -1.19 +-2
   sessions) comes entirely from comparing against bars BEFORE the entry, whose forward returns include the run-up that fired
   the signal (+0.93% pre-bar discount; +1.23% from the session open; +3.84% from two sessions back). Against bars AFTER the
   entry the excess is ~0 (same session +0.09 [-0.04,+0.21]; +-2 sessions H5 -0.17 [-0.68,+0.35], H10 +0.26 [-0.37,+0.94]);
   venue-demeaned rest-of-window POST H5 -0.56 [-1.48,+0.30], H10 -0.36 [-1.23,+0.47]. A zero-skill chase trigger on a
   random walk gives ALL -0.36 / PRE -0.94 / POST +0.01. Correct reading: entries were LATE (bought after the move), and
   forward returns from the entry equal those of random later moments = zero timing skill, not negative skill.
   (The whole-window +4.15 placebo is calendar-mixed: per-period gaps -1.50 / -1.70 / +1.07.)
2. "Longer holds earn more only through market and symbol drift" -> directionally right, CIs too narrow. The union/day-cluster
   CIs ignore the shared multi-day market path: in calendar time H5 +1.21 is not significant (date-NW [-0.17,+2.58], MBB
   [-0.19,+1.93], 6 periods t [-0.97,+2.66]); H10 +2.92 is (NW [+1.27,+4.56]) but rests on 3 periods (t [-3.08,+8.62]).
   Versus a same-venue stock at the same bar: H<=5 ~0; H10 longs +1.11 is method/phasing-dependent in calendar time (3-period t
   [+0.09,+2.07]) but drops to +0.44 [-0.67,+1.59] when the comparison stocks are matched on daily-ATR tercile -> mostly a
   high-volatility tilt in a rally; a residual selection effect at H10 can be neither established nor excluded.
3. "Signal predicts at H but exits cut before H: rejected" -> holds as "no supporting evidence" at H<=3d (F3 IC <=0, verified)
   and H5 (venue excess -0.02 [-0.87,+0.83], vol-matched -0.40), but the CIs cannot exclude a moderate edge (+0.8 pp at H5,
   ~+1.6 pp at H10, both above a 0.25% RT cost). At H10 it is untestable here (3 independent periods; F3 itself rates 5d/10d
   insufficient). "Rejected" -> "not supported in this 6-week single-regime window; H10 untestable".

## Step 5. Period-boundary sensitivity (f4v_periods.py -> f4v_periods.log) + final verdict
Run: cd work/verify/F4_exits/hcurve_stats && "C:/Users/user/anaconda3/envs/tradebot/python.exe" -B f4v_periods.py > f4v_periods.log
Non-overlapping 10-date (5-date for H5) periods, t(P-1) CI, every phase offset of the period grid over the 30 entry dates
(edge groups < 3 dates merged). The +0.09..+2.07 3-period CI quoted in step 3 used the 27 stock-long dates (one boundary);
on the 30-date grid the same contrast gives periods 1.54 / 0.31 / 1.26 and t-CI [-0.57,+2.64].
- LONG S10 minus universe (+1.11): CI excludes 0 in 4/10 phasings. ATR-matched (+0.44): 1/10. ALL S10 minus universe: 3/10.
- H-curve S10 (+2.92): 2/10 phasings exclude 0. H-curve S5 (+1.21): 0/5. S5 minus universe: 0/5.
- H10 timing vs post-entry bars flips sign with the window alone: rest of window -0.64, sc..sc+2 +0.26, sc..sc+5 +0.31,
  sc..sc+10 +1.13 [+0.22,+2.03] -> H10 contrasts are not identifiable in a 6-week window.
- Multiplicity: the same-session PRE-entry negative is z ~ 9 (bias, not multiplicity). The H10 longs cell is one of ~20
  placebo cells in F4's placebo log and its significance depends on the inference method and phasing -> not evidence.

FINAL VERDICT: WEAKENED (reran: yes; all F4 numbers reproduce exactly).
Corrected claim: Longer fixed holds of the same entries earn more mainly through market drift plus a high-volatility tilt
(no significant residual; H5 +1.21 is not significant in calendar time, H10 +2.92 is fragile on 3 periods). Entries came
AFTER the move (+0.93% above the session's earlier bars, +1.23% above the session open), but forward returns from the
entry match random LATER moments (same session +0.09 [-0.04,+0.21]; +-2 sessions ~0): zero timing skill, not worse-than-random
timing; F4's negative timing excess is a look-ahead artifact of placebo bars before the entry and is reproduced by a
zero-skill chase trigger on a random walk. "Signal predicts at H but exits cut before H" is unsupported at H<=5 sessions
(point estimates ~0, though CIs cannot exclude ~+0.8 pp) and untestable at H10 (3 periods; sign depends on window/phasing).

Repo hygiene: git -C "<repo>" status --porcelain -> empty output, exit 0 (~23:11 local). No repo files imported or written.
Housekeeping note: at ~22:55 I first copied f4_common.py, f4_prep.py, f4_replay.py, f4_placebo.py, trade_params.parquet and
orig/ into work/verify/F4_exits/ (top level) before moving my work into hcurve_stats/; those top-level copies are unmodified
duplicates of F4's originals and were left in place (another verifier's config/f4_params copies sit next to them).
