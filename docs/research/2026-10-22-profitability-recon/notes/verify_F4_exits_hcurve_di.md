# verify F4_exits — H-curve / timing-placebo claim (lens: data integrity)

Verifier: adversarial, data-integrity lens. Started 2026-10-22 ~22:52 local. Status: COMPLETE (~23:10).
Claim (F4_exits): longer holds earn more only through market/symbol drift; entry timing is worse than random; "signal predicts at
H but exits cut before H" is rejected. Evidence: H5 +1.21 / H10 +2.92 gross; symbol placebo +4.15 at H10; same-session timing
excess -0.33 (H5) / -0.35 (H10); +-2 sessions -1.19 / -1.06; longs vs random same-venue stock H10 +1.11 [-0.06,+2.29]; F3 IC <= 0.

Work dir: `recon/work/verify/F4_exits/hcurve_di/` (copies of f4_common/prep/params/replay/placebo; only change: `W` in
f4_common.py points to the work dir so inputs are rebuilt there and F4's outputs are untouched).
Python: `"C:/Users/user/anaconda3/envs/tradebot/python.exe" -B <script>` run from the work dir.

Housekeeping note: at 22:55 I briefly moved files another verifier had just copied into `verify/F4_exits/` (root) into my
subdir; I restored identical copies of the originals there within ~40 s (f4_common/prep/replay/placebo/params + config).

## Step 1 — re-execution (DONE)
- Ran from the work dir, in order: `f4_prep.py > f4_prep.log`, `f4_params.py > f4_params.log`, `f4_replay.py > f4_replay.log`,
  `f4_placebo.py > f4_placebo.log` (22:56:00-22:57:07, all .err empty).
- Result: all four logs BYTE-IDENTICAL to `work/F4_exits/*.log`; hcurve/placebo/trade_vol parquet max |diff| 0.0.
  So every quoted number reproduces exactly: H5 +1.21 [+0.39,+2.02], H10 +2.92 [+1.82,+4.08]; holds median 5.7 h, <1 d 74%,
  <3 d 94%, >=5 d 2%; symbol placebo +4.15 at H10; same-session -0.33 [-0.44,-0.23] (H5) / -0.35 [-0.46,-0.23] (H10);
  +-2 sessions -1.19 [-1.53,-0.87] / -1.06 [-1.50,-0.62]; longs vs universe H10 +1.11 [-0.06,+2.29] (day [+0.05,+2.17]).

## Step 2 — integrity checks and alternative specs (`v_alt.py > v_alt.log`, ~105 s; per-trade output `v_alt.parquet`)
Same construct as f4_placebo (open of a 1h bar -> close of last bar of session s+H, direction-signed); table range widened to
[04-15 - 12d, 05-23 + 30d) so +-k placebos are not clipped. Union-cluster CI (day-cluster CI in the log). H in {1,5,10}.
Integrity (all clean):
- Construct: trade S_H in hcurve.parquet == table value at the entry bar for all 891 trades, H=1/5/10 (max |diff| 0.0).
- Window: all entries are inside the placebo window (entry_ts 04-15 05:37 .. 05-22 17:41 UTC; the 05-27 end is exits only).
  The f4 +-2 placebo is clipped by the window edge for 92 trades (only pre- or post-entry neighbours); edge-fixed +-2:
  H5 -1.16, H10 -0.91 (f4: -1.19 / -1.06); interior 799 trades: -1.19 / -0.79.
- Session-open bars: only 11/891 replay entries are a session-open bar (futures/MET; 0 in US/UK/APAC), so bad open prints do
  not touch trade entries. Excluding open bars from the placebo average: same-session -0.18..-0.20 (still < 0).
- Duplicates: 614 unique (symbol, direction, entry_bar_ts) of 891; deduped same-session -0.37..-0.40, +-2 -0.83/-1.28/-1.15.
- Stocks only (810): same-session -0.34..-0.37, +-2 -0.74..-1.15. Entry at bar CLOSE: same-session -0.20 (all H).
- Clock-time control: the venue universe's OWN same-session excess at the trade's bar = +0.01 [-0.04,+0.06] -> the -0.33 is
  not a time-of-day artefact; it is specific to the traded names (trade minus universe: -0.36 [-0.47,-0.25]).

KEY FINDING — the negative date-matched "timing excess" comes ONLY from placebo entries placed BEFORE the actual entry:
| timing excess (trade - placebo), all 891 | H=1 | H=5 | H=10 |
|---|---|---|---|
| same session, f4 (all bars) | -0.32 [-0.43,-0.22] | -0.33 [-0.44,-0.23] | -0.35 [-0.46,-0.23] |
| same session, bars BEFORE entry | -0.94 [-1.14,-0.74] | -0.96 [-1.16,-0.76] | -1.02 [-1.24,-0.80] |
| same session, bars AFTER entry | +0.09 [-0.04,+0.21] | +0.09 [-0.04,+0.21] | +0.10 [-0.04,+0.23] |
| +-2 sessions, f4 | -0.82 [-1.16,-0.46] | -1.19 [-1.53,-0.87] | -1.06 [-1.50,-0.62] |
| +-2 sessions, bars BEFORE entry | -1.66 [-2.03,-1.28] | -2.31 [-2.81,-1.85] | -2.20 [-2.84,-1.59] |
| +-2 sessions, bars AFTER entry | -0.02 [-0.45,+0.44] | -0.17 [-0.68,+0.35] | +0.26 [-0.37,+0.94] |
| same clock hour, sessions s+1..s+5 | -0.14 [-0.55,+0.32] | -0.40 [-1.35,+0.55] | +0.30 [-0.58,+1.18] |
| same clock hour, sessions s-5..s-1 | -1.06 [-1.47,-0.63] | -3.25 [-4.02,-2.55] | -2.89 [-3.76,-2.00] |
| undated window (f4 pb) | -0.29 [-0.65,+0.10] | -0.94 [-1.76,-0.16] | -1.23 [-2.09,-0.35] |
| undated, bars after entry only | -0.20 [-0.57,+0.22] | -1.25 [-2.12,-0.42] | -0.64 [-1.48,+0.16] |
| undated, bars before entry only | -0.54 [-0.91,-0.15] | -1.39 [-2.23,-0.56] | -1.63 [-2.61,-0.59] |
Same pattern deduped, stocks-only, long stocks, interior (see v_alt.log).
Reading (measured, not simulated): same-session bars BEFORE the entry were ~1% cheaper (-0.94), while the venue universe's own
same-session excess at that bar is +0.01, so the pre-entry run-up is specific to the selected names (the move that triggered the
score). Analytically, any placebo that includes pre-signal bars favours the placebo under selection on a past run-up; not
simulated here. Against forward-feasible random timing (entering later the same session, within 2
sessions, or at the same clock hour 1-5 sessions later) the trade is indistinguishable (~0, every CI spans 0). The undated
"bars after entry" H5 -1.25 is not date-matched (later-window drift); its date-matched analogues are ~0.
By venue (MEANS WITHOUT CIs, indicative only; the US H10 pocket is post-hoc) (H1 same-session): US -0.80 (pre-entry bars -2.13), EU +0.07, UK +0.10, APAC -0.06 -> "bought after its own intraday
move" is a US (5m-live) phenomenon. H10 forward-feasible (+-2 after / same-hour after): US +1.35 / +2.17, APAC -0.96 / -2.24,
UK -0.94 / -1.54, MET -1.28 / -3.23 -> venue-heterogeneous, pooled ~0.

Selection (H10) with a volatility control: same-venue universe restricted to the trade's daily-ATR14 quintile on the entry date:
all +0.56 [-0.51,+1.62] (f4 unmatched +0.99 [-0.14,+2.14]); long stocks +0.51 [-0.57,+1.63], day [-0.45,+1.61]
(f4 +1.11 [-0.06,+2.29], day [+0.05,+2.17]). H1/H5 ~0 either way. About half of the H10 selection excess is volatility/beta;
the day-cluster CI no longer excludes 0.

## Verdict (data-integrity lens): WEAKENED
- Numbers: reproduced exactly; joins, session alignment, window membership, duplicates, futures and open-print checks are clean
  or immaterial.
- "Longer holds earn more only through drift": holds (universe selection+timing ~0 at H1/H5; H10 +0.99 -> +0.56 after ATR
  matching, CI spans 0).
- "Entry timing is worse than random": NOT supported as a forward-looking statement. The date-matched placebos are negative
  only because they include entries BEFORE the signal fired (pre-signal run-up, mostly US intraday). Versus random entries
  after the signal the timing excess is ~0 at every H -> timing carries no information (neither better nor worse), consistent
  with F3 (IC zero-to-slightly-negative). What is real: the bot bought after the move (US same-session pre-entry bars ~2% cheaper).
- "Hypothesis rejected": supported at H <= 5 (F3 IC <= 0 at 1h-3d, universe ~0, forward-feasible timing ~0); at H10 the evidence
  is "no edge shown" (point estimates +0.3..+0.6 with CIs spanning 0 on 2-3 independent periods), not a rejection.
- Not checked (timebox ~25 min, used ~35): 60d-beta adjustment (ATR quintile used as proxy), survivorship of the universe list
  (current scanner universe, not window-era), effective N / bootstrap coverage (left to hcurve_stats).
- Caveat on the ATR-matched universe: it includes the trade's own symbol (~1/20 of a US quintile), which pulls the H10 selection
  excess slightly toward 0; not enough to change the verdict.
- Literal fact kept: a random-timing strategy over the same names across the window still out-earned the trades (undated +4.15 vs
  +2.92 at H10; undated after-entry-only H5 -1.25 [-2.12,-0.42]); the claim fails on attribution (when in the window the bot
  traded + the pre-signal run-up), not on that number.
- Repo: `git -C "<repo>" status --porcelain` -> empty output, exit 0 (~23:08 local).
