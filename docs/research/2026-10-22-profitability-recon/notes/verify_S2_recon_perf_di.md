# verify_S2_recon_perf_di — adversarial data-integrity check: not-ok (38) vs ok (513) entry performance

Status: FINAL — verdict CONFIRMED (reran)
Claim (S2_recon): whether the 38 non-qualifying 1h/4h entries performed better or worse than the 513 qualifying ones:
INSUFFICIENT EVIDENCE. Pooled mean ret_net -0.35% vs -0.91% (diff +0.56 pp, CI [-0.28, +1.46]) is confounded by class
(36/38 not-ok non-EU; 335/513 ok EU 4h, worst class -1.11%); within-class directions disagree
(ASIA +0.105 vs -0.756; FUT -0.555 vs +0.066; EM -0.31 vs -1.42). N = 38 entries in 23 clusters.
Lens: data integrity (joins, windows, duplicates, tz, labels, survivorship, look-ahead) + alternative specifications.
Work dir: C:/Users/user/AppData/Local/Temp/claude/C--Users-user-OneDrive-Dokumente-13-Claude-ai-Personal-Tradebot/20ca5cfc-99be-4486-b6ab-7a3076fe9f95/scratchpad/recon/work/verify/S2_recon/di_perf/
(copies of s2_replay.py [byte-identical], s2_analyze.py, s2_extra.py from work/S2_recon)

## Log
1. Copied scripts; started `"C:/Users/user/anaconda3/envs/tradebot/python.exe" -B s2_replay.py 4` in di_perf (out/replay_full.log).
2. Replay (270 s): symbols 231, rows 686,267, runs 14,695, trades 551. out/trades_comp.parquet IDENTICAL to S2's (sorted by
   trade_id: max |diff| 0 on s_comp_entry/k/n, q_comp equal). s2_analyze.py copy with only O repointed (diff
   --strip-trailing-cr vs original = only that line) -> out/analyze.txt section G reproduces EXACTLY: 38/551; not-ok
   mean ret_net -0.347 vs ok -0.906; diff +0.559 CI [-0.281, 1.464] (365 clusters, B=1000, seed 12345); class table
   identical (ASIA +0.105/-0.756, EM -0.310/-1.419, EU -3.370/-1.113, FUT -0.555/+0.066). comp_ok vector identical.
3. v1_explore.py (out/v1_explore_s2input.txt): ret_net_pct == pnl_net/notional_recorded*100 (|diff| 4e-15); no dup ids;
   labels clean; thr MAX 40 else 45; 1 mixed cluster (MTN 05-11: MAX ok at 40, 3 others not-ok at 45).
   Composition differs beyond class: had_partial_exit not-ok 26% vs ok 14% (ASIA 47% vs 11%); FX-mislabel set
   (native ccy booked as USD) ok 17.3% vs not-ok 5.3% (2: EDP.LS, NOKIA.HE); exits: ok 40% EOD/FRIDAY_CLOSE (EU) vs
   not-ok 2.6%; not-ok STOP_LOSS 21% vs 7%. Not-ok spans only 13 UTC days (23 clusters, 23 scan batches).
   FUT not-ok = 11/13 MET-FUT (+1 MES-FUT -338.74, +1 ZC-FUT); FUT ok = 39/68 MET-FUT. All 14 not-ok symbols also have ok entries.
   Frozen-frame duplicate: ZC-FUT CARVER 04-28 15:02 (not-ok) and 17:22 (ok): identical entry_price 472.0 and live score 76.21.
   Pre-9977295 (2026-04-29 18:03 UTC) entries book entry_price = live-frame last close, not the live tick (git show 9977295):
   222/551 entries (8 not-ok incl. MES-FUT outlier).
4. v2_altspec.py (out/v2_altspec_s2input.txt): 12 specs x 3 cluster defs, B=4000 seed 20261022 -> see Results.
   Re-run on my own replay's trades_eval.parquet (out/v2_altspec_own.txt): identical output.
5. v3_misc.py (out/v3_misc.txt): class ranking; DB positions (read-only); booked entry price vs Yahoo 1h bar range.
6. v4_clean.py (out/v4_clean.txt): signed entry-price contamination; per-class table on the clean post-fix subset.

## Results
### R1. Reproduction: EXACT (independent replay + section G). All claim numbers match to the printed digit.

### R2. Alternative specifications (not-ok minus ok, pp; 95% CI cluster_id / UTC day; B=4000)
| spec | n (not-ok) | pooled | class-stratified (ATT) | symbol-stratified (ATT) |
|---|---|---|---|---|
| S2 baseline net | 551 (38) | +0.56 [-0.32,+1.46] / [-0.80,+1.76] | +0.22 [-0.71,+1.15] / [-0.98,+1.38] | +0.23 [-0.79,+1.23] / [-1.11,+1.59] |
| gross (no fees) | 551 (38) | +0.22 [-0.59,+1.09] | +0.30 [-0.57,+1.18] | +0.29 [-0.70,+1.27] |
| excl. FX-mislabel set, net | 460 (36) | +0.57 [-0.22,+1.49] | +0.35 [-0.50,+1.31] | +0.34 [-0.62,+1.43] |
| post-9977295 only (entry = live tick), net | 329 (30) | +1.46 [+0.46,+2.44] / [+0.20,+2.61] | +0.70 [-0.32,+1.74] / [-0.49,+1.96] | +0.77 [-0.28,+1.82] / [-0.77,+2.17] |
| post-9977295 only, gross | 329 (30) | +0.89 [+0.01,+1.90] / [-0.22,+1.99] | +0.76 [-0.22,+1.84] | +0.83 [-0.27,+1.86] |
| in signal window only, net | 348 (30) | +1.22 [+0.24,+2.24] / [-0.21,+2.49] | +0.67 [-0.37,+1.71] | +0.66 [-0.50,+1.74] |
| excl. MES-FUT outlier | 550 (37) | +0.58 [-0.30,+1.48] | +0.25 [-0.65,+1.17] | +0.29 [-0.71,+1.29] |
| excl. MET-FUT | 501 (27) | +0.75 [-0.42,+2.01] | +0.59 [-0.63,+1.78] | +0.62 [-0.65,+1.99] |
| + est. partial legs, net | 551 (38) | +0.56 [-0.27,+1.35] | +0.22 [-0.64,+1.05] | +0.23 [-0.68,+1.18] |
| winsorised 1/99%, net | 551 (38) | +0.60 [-0.22,+1.49] | +0.22 [-0.64,+1.15] | +0.28 [-0.66,+1.30] |
Every class- or symbol-stratified CI spans zero under every spec and cluster definition; all stratified point estimates
are positive (+0.22..+0.83). Only POOLED comparisons on the post-fix / in-window subsets exclude zero; stratification
halves them, i.e. the class-confounding argument is exactly what keeps the verdict at "insufficient evidence".

### R3. Per class (net; CI cluster / day): ASIA +0.86 [-0.59,+2.64]/[-1.41,+3.37] (10 clusters, 6 days);
EM +1.11 [+0.31,+2.00] (2 clusters, 2 days: degenerate bootstrap); EU -2.26 [-5.92,+1.44] (2 entries);
FUT -0.62 [-1.17,-0.05]/[-1.18,-0.12] (9 clusters, 5 days; 11/13 MET-FUT): nominally significant, unadjusted for 4 class tests.
Clean post-fix subset: ASIA +1.89, EM +1.07, EU -1.16, FUT -0.75 (10 MET-FUT, 3 days) -> directions still disagree.
Symbol-matched (14 symbols with both groups; every not-ok symbol has ok entries): not-ok better in 8, worse in 6, sign test p=0.79.
Dose-response, all 551 entries: ret_net on gap_dir (live minus completed score, trade direction) with class FE: -0.06 pp per
10 pts [-0.34,+0.20] cluster, [-0.44,+0.26] day; symbol FE -0.02 [-0.32,+0.24]. No detectable effect.

### R4. Data-integrity findings (not mentioned in the claim; none overturns it)
- Pre-9977295 entries (before 2026-04-29 18:03 UTC; 214 ok, 8 not-ok) book entry_price = live-frame last close. Booked price lies
  OUTSIDE the Yahoo 1h bar [low, high] at entry for 55% of pre-fix ok entries (median 48 bps outside; p90 |price/bar close-1| 300 bps;
  e.g. STMPA.PA -9.2%, IFX.DE -4.4..-5.4%) vs 4.7% of post-fix ok. Pre-fix ok mean ret_net -0.17% vs post-fix ok -1.44%.
- FX-mislabel set (fees on the wrong scale): 89 of 91 such trades are ok-group EU entries (EU ok fee mean 90 bps vs median 25).
- Partial legs missing from the ledger: had_partial not-ok 26% vs ok 14% (ASIA 47% vs 11%); adding estimates changes nothing.
- Survivorship: 19 positions open at shutdown are all EU 4h entries of 2026-05-26 08:34 (excluded from both groups; would sit in the
  ok/EU stratum, cannot move the not-ok side).
- Frozen-frame duplicate pair ZC-FUT CARVER 04-28 15:02 (not-ok) / 17:22 (ok), identical entry price 472.0 and live score 76.21.
- Wording nit: "EU 4h, the worst class (-1.11%)" holds by $ (-5,116) but not by mean return: EM 1h is worse (ok -1.42%, all -1.23% vs EU -1.11%/-1.13%).
- Effective N for the not-ok side: 38 entries, 23 clusters, 23 scan batches, but only 13 UTC days.
- Caveat on v4 'favourable-booking' bps (benchmark = 1h bar (open+close)/2): biased for entries placed minutes into a bar
  (Asian 1h stubs), so the +18.6 bps for post-fix not-ok entries is not used; at face value it is ~0.2 pp, immaterial.

## Verdict: CONFIRMED (reran = true)
Insufficient evidence holds under every class- or symbol-stratified specification, cluster definition, and data-integrity
cleaning tried. Refinements: (1) "EU 4h the worst class" is true by $ but not by mean return (EM 1h worse); the confounding
argument still holds because EU is worse than ASIA/FUT, which carry 32/38 not-ok entries. (2) The honest unit is the UTC day
(13 days on the not-ok side): pooled day CI [-0.80, +1.76]. (3) Removing pre-9977295 stale-price entries makes the POOLED gap
significant (+1.46 [+0.46, +2.44]) but the stratified gap still spans zero (+0.70 [-0.32, +1.74]). (4) FUT within-class -0.62
excludes zero nominally (9 clusters/5 days, 11/13 MET-FUT, unadjusted for 4 tests); EM's excluding-zero CI rests on 2 clusters.
Opposite-signed nominal results reinforce "no consistent direction".

## Reproduce (READ-ONLY; cwd = di_perf; tradebot python)
- "C:/Users/user/anaconda3/envs/tradebot/python.exe" -B s2_replay.py 4   (270 s; out/trades_comp.parquet identical to S2's)
- "C:/Users/user/anaconda3/envs/tradebot/python.exe" -I s2_analyze.py > out/analyze.txt   (only O repointed; B=1000 seed 12345)
- "C:/Users/user/anaconda3/envs/tradebot/python.exe" -I v1_explore.py [trades_eval] > out/v1_explore_s2input.txt
- "C:/Users/user/anaconda3/envs/tradebot/python.exe" -I v2_altspec.py [trades_eval] > out/v2_altspec_{s2input,own}.txt   (B=4000 seed 20261022)
- "C:/Users/user/anaconda3/envs/tradebot/python.exe" -I v3_misc.py > out/v3_misc.txt ; ... -I v4_clean.py > out/v4_clean.txt
Final `git -C <repo> status --porcelain`: empty (0 lines).

Status: FINAL
