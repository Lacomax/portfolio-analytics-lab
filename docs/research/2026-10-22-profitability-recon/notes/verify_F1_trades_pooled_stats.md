# verify F1_trades — pooled expectancy claim, statistics lens (adversarial)

Claim under test (F1_trades): pooled gross expectancy is statistically zero and too small to pay costs.
Mean gross -0.115%/trade, 95% CI [-0.379,+0.137] (union clusters), [-0.494,+0.236] (30 day-clusters); both upper bounds
< realistic cost floor ~0.32% (US median fee 22 bps + median IB RT slippage 9.5 bps) and < booked mean cost 0.50%.
Net -0.616% [-0.889,-0.349]. Index-excess -0.248% [-0.524,+0.022]. Edge >= 0.5% excluded for pooled, HYBRID, MAX, SMART;
not excluded for CON / CARVER (MDE 0.56-0.60%).

Work dir: C:/Users/user/AppData/Local/Temp/claude/C--Users-user-OneDrive-Dokumente-13-Claude-ai-Personal-Tradebot/20ca5cfc-99be-4486-b6ab-7a3076fe9f95/scratchpad/recon/work/verify/F1_trades/pooled_stats
(subfolder; other verifiers write in verify/F1_trades/ and verify/F1_trades/pooled_di, stats_lens)
Python: "C:/Users/user/anaconda3/envs/tradebot/python.exe" -B <script>, run from the work dir.

## Step 1 — exact re-run (DONE)
- Copied f1_common.py, slices.py, decomp.py, ib_compare.py (md5 identical); only change: `W` in f1_common.py -> my folder.
- Ran: slices.py > slices.log ; decomp.py > decomp.log ; ib_compare.py > ib_compare.log (28 s total, empty stderr).
- `cmp` vs originals: slices.log, slices_all.csv, decomp.log, ib_compare.log are all BYTE-IDENTICAL.
  => every cited number reproduces exactly (exp_gross -0.115, CI -0.379/+0.137, day CI -0.494/+0.236, net -0.616 (ci_hi -0.349),
  excess -0.248 [-0.524,+0.022], MDE 0.331, WR 49.7%, payoff 0.869, PF gross$ 0.713, PF net$ 0.50; US med fee 22.467 bps;
  RT slippage median 9.5 bps).

## Step 2 — dependence schemes x CI methods (v1_pooled_bounds.py -> v1_pooled_bounds.log / .csv, 62 s) (DONE)
Command: cd work/verify/F1_trades/pooled_stats && "C:/Users/user/anaconda3/envs/tradebot/python.exe" -B v1_pooled_bounds.py > v1_pooled_bounds.log
Schemes: ucl(410, F1 baseline), cluster_id(609), entry-day(30), exit-day(32), symbol(164), episode(258 = ucl U same symbol+dir
with overlapping [entry,exit]; 23 episodes span >1 entry day; NOKIA.HE +19% pair is one cluster), venue-overlap(29, stress),
ISO week(6, stress), Driscoll-Kraay over entry-day scores (Bartlett L=1..4, t(29)), two-way CGM symbol x day / episode x day /
episode x exit-day, moving-block bootstrap over entry days (b=3,5). CI methods: CR1 t(G-1); pairs percentile (F1 method);
restricted wild cluster bootstrap-t (WCR, Webb 6-pt, B=9,999, inverted for the 97.5% bound). Note: ucl is nested in day
(0 ucl span >1 day) so two-way ucl x day == day.

POOLED gross (mean -0.115):
| scheme | G | SE | N_eff | UB95 t | UB95 pairs | UB95 wild | p(mu>=0.32) t / wild | p(mu>=0.50) t / wild |
| ucl (F1) | 410 | 0.133 | 367 | 0.146 | 0.137 | 0.146 | .0006/.0004 | <.0001 |
| episode | 258 | 0.154 | 275 | 0.187 | 0.168 | 0.200 | .0025/.0022 | <.001 |
| entry day | 30 | 0.188 | 183 | 0.269 | 0.228 | 0.263 | .014/.011 | .001/.001 |
| exit day | 32 | 0.192 | 176 | 0.276 | 0.229 | 0.274 | .015/.015 | .002/.0004 |
| 2-way symbol x day | 30 | 0.195 | 171 | 0.284 | - | - | .017 | .002 |
| DK entry-day L1/L2/L3/L4 | 30 | 0.215/0.221/0.217/0.207 | 140/132/138/151 | 0.325/0.337/0.328/0.309 | - | - | .026/.029/.027/.022 | .004/.005/.004/.003 |
| MBB days b3/b5 | 30 | - | - | - | 0.250/0.201 | - | - | - |
| week (stress) | 6 | 0.257 | 98 | 0.546 | 0.307 | 0.381 | .076/.055 | .031/.018 |
=> Gross CI contains 0 under every scheme (WCR p(mu>0) 0.67-0.80): "statistically zero" holds.
=> mu >= 0.50 rejected under every reasonable scheme (p <= 0.005); only the 6-week-cluster CR-t bound (0.546) crosses 0.5
   (wild week bound 0.381, p 0.018).
=> FRAGILE: the "upper bound < 0.32 floor" sub-claim. Under Driscoll-Kraay (serial dependence across entry days) the
   two-sided 95% UB is 0.309-0.337 (L1-L3 > 0.32). mu>=0.32 is still rejected one-sided at 5% (p 0.022-0.029) but NOT at the
   one-sided 2.5% level that a two-sided 95% CI implies. Margin vs 0.32 is +-2 bps of spec choice, not robust.
=> Pooled MDE (80%/5% one-sided) = 2.486 x SE: 0.33 (ucl) but 0.47 (day) and 0.51-0.55 (DK). F1's MDE 0.331 is optimistic.

NET (mean -0.616): UB95 -0.34 (ucl) ... -0.14 (DK L2); week CR-t +0.06 (stress; pairs -0.165). Net < 0 robust under all
reasonable schemes; F1's [-0.889,-0.349] is the narrowest (ucl) version.
EXCESS (mean -0.248): UB95 +0.02 (ucl), +0.12/+0.17 (day pairs/t), +0.21-0.24 (DK). Not distinguishable from 0 except
cluster_id (UB -0.012). Claim's "[-0.524,+0.022]" is spec-dependent but its reading (not sig.) is the robust one.

PER PORTFOLIO gross, UB95 (max over reasonable schemes/methods; p(mu>=0.5) worst reasonable):
- HYBRID mean -0.324: UB ucl 0.031-0.046, day 0.12-0.19, DK 0.27-0.31, 2-way episode x exit-day 0.311; p(>=0.5) <= 0.007. Exclusion robust per-CI (but see Holm, step 4).
- MAX mean -0.532: UB < 0 under all reasonable schemes (max -0.056 DK L4). Exclusion ROBUST (UB < 0 even).
- SMART mean -0.075: UB ucl 0.29-0.30, day 0.39-0.42, DK 0.37-0.42; p(>=0.5) day t .010 / wild .012, DK .011-.013.
  Exclusion holds per-CI at 95%, but with family-wise correction over the 5 portfolios (Holm/Bonferroni, one-sided 2.5%:
  threshold .005-.0083 for SMART's rank) it FAILS under day/DK clustering; it survives Holm at one-sided 5%. Marginal.
- CON mean +0.094 (UB 0.57-0.75) and CARVER +0.261 (UB 0.70-0.85): not excluded, as claimed.

## Step 3 — estimand / sample variants, serial dependence, cost floors (v2_estimands.py -> v2_estimands.log) (DONE)
Command: cd work/verify/F1_trades/pooled_stats && "C:/Users/user/anaconda3/envs/tradebot/python.exe" -B v2_estimands.py > v2_estimands.log
Cross-check: "C:/Users/user/anaconda3/python.exe" -B v3_sm_check.py > v3_sm_check.log (statsmodels): CR day SE 0.1882 and ucl SE
0.1331 identical; statsmodels Driscoll-Kraay (hac-groupsum, no T/(T-1)) SE L1-L4 0.2117/0.2177/0.2130/0.2039 -> UB95 t(29)
0.318/0.330/0.320/0.302 (mine incl. T/(T-1): 0.325/0.337/0.328/0.309). => the DK upper bound straddles 0.32.

Variants (gross %/trade; UB95 ucl-pairs / day-t / DK2-t; p(mu>=0.32), p(mu>=0.50) under DK2):
- baseline -0.115: 0.139 / 0.269 / 0.338; p .029 / .005
- winsor 1/99 -0.144: 0.085 / 0.206 / 0.272; .015 / .002
- stocks only (811) -0.139: 0.143 / 0.272 / 0.349; .032 / .006   <- DK UB > 0.32
- US only (365) +0.007: 0.276 / 0.325 / 0.304; .020 / .001 (US cost: median floor 32 bps, mean 33.4 bps -> borderline)
- drop 121 stale paper entries -0.178: 0.021 / 0.114 / 0.191; .005 / .0004
- CARVER 136 CLOSED re-priced at IB fills -0.167: 0.080 / 0.206 / 0.273; .016 / .002
- USD FX-corrected notional-weighted: -0.200% [ucl -0.454,+0.065; day -0.551,+0.105] (futures = 45% of notional; stocks-only -0.369%)
- per-unit means: ucl-means -0.060 [-0.291,+0.169]; episode-means -0.109 [-0.311,+0.095]
- equal weight per ENTRY DAY: +0.075, t-UB +0.531 (T=30). Sign flips: the pooled negative mean is carried by crowded days.
  Not a valid cost test (costs are per trade), descriptive only.
- Outlier influence (outcome-selected, fragility only): drop worst 1/3/5 episodes (29/48/69 trades) -> mean -0.033/+0.045/+0.093,
  DK UB 0.354/0.375/0.394, p(>=0.32) .036/.050/.067, p(>=0.50) .004/.004/.005. Drop worst entry day 04-22 (48 tr) -> +0.001, DK UB 0.379.
  => the NEGATIVE sign of the pooled mean rests on ~3 clustered episodes; "statistically zero" is the right reading, and
  mu >= 0.50 stays rejected even after removing the worst episodes/day.
- Serial dependence of entry-day series: day score sums ACF1..5 = +0.31, -0.04, -0.20, -0.19, -0.34; LB(5) = 10.3, p = 0.068;
  day means ACF1 = +0.37, LB(5) p = 0.34 (2 SE ~ 0.37). Lag-1 dependence is marginal but positive and mechanistically expected
  (median hold 5.7 h, p75 24 h, p90 48 h; 23 episodes span >1 entry day) -> HAC/DK is a reasonable spec, not a stress test.
- Cost floors: claim floor 32.0 bps (US median fee 22.5 + median RT slip 9.5) reproduces. Venue-mix floor (each venue at
  min(own, US) median fee, +9.5 slip except CME) = 30.6 bps. Using MEANS (the right quantity for expectancy): US 28.3 + 5.1 =
  33.4 bps; pooled booked mean fee 50.1 bps; + CARVER mean RT slip 32.3 = 82 bps. The median-based floor is a low (lenient) floor.
- PF: "gross PF 0.71" is USD-weighted (futures-dominated); per-trade %-weighted gross PF = 0.87. Net CI [-0.889,-0.349] reproduces.

## Verdict (statistics lens): WEAKENED (directionally right; one sub-claim and the stated precision are fragile)
Robust under every reasonable spec: gross indistinguishable from 0 (all CIs contain 0; WCR p(mu>0) 0.67-0.80); mu >= 0.50
rejected for pooled (p <= 0.006 incl. outlier-trimmed variants), HYBRID (<= .007) and MAX (UB < 0); net < 0 (UB <= -0.14);
CON/CARVER not excludable. Fragile: (1) "both UBs below the ~0.32% floor": true for the two cited specs, but Driscoll-Kraay
over entry days gives UB 0.30-0.34 (stocks-only 0.35); mu >= 0.32 rejected only at one-sided 5% (p .02-.03), not at the 2.5%
implied by a 95% CI. (2) F1's pooled MDE 0.33% assumes union-cluster independence; with day-level dependence the SE is
0.19-0.22, N_eff 130-183 (of 892), MDE 0.47-0.55%. (3) SMART exclusion: per-CI yes (UB <= 0.42), but with Holm/Bonferroni
over the 5 portfolios at one-sided 2.5% it fails under day/DK clustering (p .010-.013); passes at one-sided 5%.
(4) The F1 day-cluster CI [-0.494,+0.236] is a percentile pairs bootstrap with G=30; CR1-t(29) gives [-0.500,+0.269] and
the restricted wild (Webb) bootstrap [-0.513,+0.263].

Repo: git -C "<repo>" status --porcelain -> empty (clean), checked after all runs.

## Step 4 — Holm across the 5 portfolios, H0: mu >= 0.5 (v4_holm.py -> v4_holm.log, t-based p from v1 csv) (DONE)
Command: "C:/Users/user/anaconda3/envs/tradebot/python.exe" -B v4_holm.py > v4_holm.log
- Per-CI (95%, no multiplicity): HYBRID, MAX, SMART excluded under every reasonable scheme (as claimed).
- Holm, one-sided 2.5% (= family version of the 95% CIs): MAX rejected under every reasonable scheme; HYBRID fails under
  DK L4 and 2-way episode x exit-day (p .0066-.0067 vs .00625); SMART fails under day, exit-day, DK L1-L4 and 2-way (p .007-.013).
- Holm, one-sided 5%: MAX, HYBRID, SMART all rejected under every reasonable scheme. Week (6 clusters, stress): only MAX at 5%.
=> Consistent statement: exclusion of a >=0.5% edge is robust for pooled and MAX; HYBRID and SMART are excluded per-CI and
   family-wise at 5%, marginal family-wise at 2.5% under day-level dependence.

Direction of the fragility: the 0.32-floor sub-claim only bends on AS-BOOKED paper prices + DK. The variants that correct
known paper optimism (drop stale entries, CARVER at IB fills, winsorize) put the DK UB back at 0.19-0.27. The variants that
push it up (drop worst episodes, day-equal weighting) are outcome-selected or not a per-trade cost test. "Weakened" does NOT
mean an edge might exist; it means F1's precision (CI width, MDE 0.33) is overstated.
