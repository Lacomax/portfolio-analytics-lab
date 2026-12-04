# verify_F2_costs_stats — adversarial STATISTICS check of the F2_costs break-even claim

Verifier lens: statistics (re-run; effective N, autocorrelation, multiple testing, CI method, alternative specs).
Started 2026-10-22 ~22:30 local. Status: COMPLETE (verdict: WEAKENED, see end).
Work dir: recon/work/verify/F2_costs/stats_breakeven/ (orig/ = untouched copies of F2 scripts + F2 outputs).
Python: "C:/Users/user/anaconda3/envs/tradebot/python.exe" -B. DB not touched directly (only via F2's f2_a, which opens ?mode=ro).
(Another verifier, data-integrity lens, works in recon/work/verify/F2_costs/ and rerun/; notes/verify_F2_costs_di.md.)

## Claim under test
Mean gross -0.127%/trade [-0.348,+0.097] (869 ex-JP, 595 clusters). IBIE EUR-base @EUR 2,000: Tiered -0.335 [-0.558,-0.109];
Tiered+slip -0.444 [-0.666,-0.217]; Fixed -0.420 [-0.645,-0.195]; recorded -0.633. Position-level incl. 153 partial legs +
split costs -0.338 [-0.547,-0.129]. p* 0.63 (0.68 recorded) vs realized gross win rate 0.50. Futures only positive gross point
estimate +0.115 [-0.255,+0.526], ~0 after costs.

## Step 1 — exact re-execution (DONE)
- Copied f2_common.py, f2_a_as_were.py, f2_b_breakeven.py, f2_e_sensitivity.py, f2_e_check.py to stats_breakeven/ (+ pristine
  copies in orig/, md5 identical to work/F2_costs). ONLY change: f2_common.WORK -> recon/work/verify/F2_costs/stats_breakeven.
- Cmd (from stats_breakeven/): python -B f2_a_as_were.py > f2_a_as_were_output.txt ; python -B f2_b_breakeven.py >
  f2_b_breakeven_output.txt ; python -B f2_e_sensitivity.py > f2_e_sensitivity_output.txt ; python -B f2_e_check.py
- Result: A, B, E outputs byte-identical to F2's (diff clean), stderr empty. f2_e_check: 153 parents, final-row mean
  +1.927% -> position +1.945%. All claim numbers reproduce exactly.
- CI method in F2: percentile cluster bootstrap, B=2000, fixed seed, clusters = cluster_id = same symbol+direction entered
  within 30 min of the cluster's first entry (02_exports_manifest §3). So trades in the SAME scan batch / same day / same
  market shock but different symbols are resampled as INDEPENDENT. That is the main thing to stress.

## Step 2 — alternative specifications (DONE)
Script: stats_breakeven/v_stats.py -> v_stats_output.txt (cmd: python -B v_stats.py > v_stats_output.txt; ~70 s, stderr empty).
Input = MY re-run's f2_b_trades_costed.parquet. Vectorised pairs-cluster bootstrap B=10,000; CR1-t (t_{G-1}); wild-cluster
bootstrap-t (Webb 6-pt, B=10,000; p from the null-restricted version); circular block bootstrap over entry days (L=1,3,5);
2-way CGM (symbol x entry day; cluster_id x entry day).

### S0 reproduction: F2's cluster_boot_ci gives exactly the claimed CIs; my B=10k draws give slightly wider ones
(gross [-0.360,+0.104] vs F2 [-0.348,+0.097]; tiered [-0.569,-0.102] vs [-0.558,-0.109]) = Monte Carlo noise of B=2000.

### S1 dependence: F2's clusters miss cross-symbol, same-day co-movement (MAIN FINDING)
- Same-scan-batch, DIFFERENT-symbol pairs (343): corr of gross % = +0.215. ICC(gross) by entry day 0.122 at ~29 trades/day
  (ANOVA deff ~4.4). F2's cluster_id = same symbol+direction within 30 min -> those pairs are resampled as independent.
- SE of the mean vs iid: cluster_id 1.33x (N_eff 489); scan batch 1.31x (508); symbol 1.65x (318); market x day 2.08x (201);
  entry day 2.16x (N_eff 186); exit day 2.16x (187); 2-way symbol x day 2.25x (172); ISO week 2.94x (G=6, too few).
- Mean, 95% CI by dependence structure (pairs percentile | CR1-t | wild-t; WCR two-sided p):
  gross       cluster_id -0.127 [-0.360,+0.104] | entry day [-0.505,+0.215] | [-0.511,+0.257] | [-0.504,+0.258] p=0.52
  net tiered  cluster_id -0.335 [-0.569,-0.102] | entry day [-0.713,+0.011] | [-0.721,+0.052] | [-0.717,+0.051] p=0.085
              exit day [-0.727,-0.000] / CR1 [-0.722,+0.052]; market x day [-0.708,+0.014]; 2-way sym x day CR1 [-0.737,+0.067]
              block L=3 [-0.790,+0.028]; one-sided P(net>0) ~0.02-0.04 under day structures.
  net t+slip  entry day [-0.825,-0.099] | [-0.830,-0.058] | [-0.824,-0.060] p=0.020 ; 2-way [-0.846,-0.042]; week CR1 [-1.10,+0.21]
  net fixed   entry day [-0.803,-0.073] | [-0.810,-0.031] | [-0.805,-0.032] p=0.029 ; 2-way [-0.828,-0.013]; week CR1 [-1.09,+0.25]
  net recorded entry day [-1.032,-0.261], p=0.003; survives everything except CR1-t on 6 weeks.
=> Tiered (commission+tax+FX only) loses its "CI excludes 0" under any day-level dependence; Tiered+slip and Fixed survive
   (narrowly); only a 6-week clustering (unreliable, G=6) kills them.

### S2 autocorrelation
- Daily mean gross by entry day (D=30): ACF(1) +0.369 (band +-0.37), Ljung-Box Q(5)=5.41 p=0.37 -> weak.
- Within-portfolio trade-order ACF(1): CON +0.242 (> band 0.178), HYB +0.123, MAX +0.133, SMT +0.118, CVR -0.022 -> mostly
  positive serial dependence; iid-within-portfolio assumption is optimistic.

### S3 point-estimate robustness (gross %, entry-day CI)
- median +0.000 [-0.271,+0.121]; 10% trimmed -0.112; wins 1/99 -0.155; wins 5/95 -0.113; cluster-weighted -0.080;
  batch-weighted -0.087; DAY-weighted (mean of daily means) +0.051 [-0.410,+0.512]; long-only -0.149; short-only +0.097 (n=80);
  ex-futures -0.152; ex-FX-bug -0.068; backfill rows -0.299 vs live_insert rows +0.071; halves -0.149 / -0.105.
- Dollar-weighted (stocks with true-USD notional, n=697): -0.313 [-0.604,-0.026] (day) -> bigger tickets did worse.
=> sign of the gross point estimate flips with reasonable weighting; all specs consistent with ~0. "No gross edge" holds as
   "no evidence of a gross edge".

### S4 subgroups (entry-day CR1-t, Holm over 5)
- Portfolios gross: CARVER +0.256 (p 0.31), CON +0.101, SMART -0.073, HYB -0.356, MAX -0.532 (p 0.022, Holm 0.11).
  Net tiered: CARVER +0.074 (POSITIVE point estimate), CON -0.104, SMT -0.283, HYB -0.573, MAX -0.760.
  Net tiered+slip Holm one-sided p(net<0): HYB 0.023, MAX 0.002 significant; CVR 0.45, CON 0.44, SMT 0.15 NOT.
- Markets gross: futures +0.115, US-listed +0.007 (ALSO POSITIVE - contradicts "futures had the only positive gross point
  estimate"; F2's own B3 shows US +0.007 and E1 US +0.014), EU -0.187, UK -0.446, Asia -0.537 (p 0.096). No gross mean
  significant after Holm (min Holm p 0.48). Net tier+slip significant only for Asia (Holm 0.025).

### S5 cost side
- My copy of F2's ibie_rt_pct reproduces F2's column exactly. Ticket sensitivity (tiered mean RT; net; entry-day CI):
  EUR 1,000 0.298% -0.425 [-0.807,-0.076]; 1,500 0.238% -0.364 [-0.744,-0.017]; 2,000 0.208% -0.335 [-0.713,+0.011];
  2,500 0.192% -0.318 [-0.697,+0.027]; 5,000 0.179% -0.306 [-0.685,+0.040]. Fixed: 1,000 0.491%; 5,000 0.183%.
- Actual bot tickets (stocks with true-USD notional, n=697): median EUR 1,057 (NOT ~2,000); tiered RT at actual size 0.373%
  vs 0.219% at EUR 2,000 -> F2's EUR 2,000 ticket is FAVOURABLE to the strategy (costs understated vs actual sizing).
- Cheapest bound (Tiered at EUR 5k, no tax/FX/slip, 0.111% RT): net -0.238; cluster_id CI [-0.470,-0.007]; entry day
  [-0.617,+0.106], P(net>0)=0.093.

### S6 break-even win rate
- Reproduced p* 0.626 / 0.679 vs 0.497 (B2 uses ALL 892 incl JP; ex-JP basis 0.629/0.684 vs 0.496 - immaterial).
- p - p* (tiered+slip) -0.133: cluster_id CI [-0.203,-0.066]; entry day [-0.233,-0.030]. p realized day CI [0.429,0.553].
- Identity p>p* <=> mean(g) - z*L > c (z = exact zeros, 1%) -> the win-rate comparison is the SAME test as mean(net)>0,
  not independent corroboration.

### Follow-ups: stats_breakeven/v_stats2.py -> v_stats2_output.txt (helpers in v_helpers.py; ~10 s; stderr empty)
- T1 actual tickets (stocks with true-USD notional, n=720, partial shares added back): median EUR 1,106 (p25 780, p75 1,364);
  by portfolio medians CVR 1,221 / CON 1,446 / HYB 1,008 / MAX 1,102 / SMT 1,277. F2's EUR 2,000 ticket = ~1.8x actual ->
  F2's IBIE re-pricing is a favourable (low-cost) case; at actual size Tiered RT ~0.37% (v_stats S5) -> net more negative.
- T2 E1 position-level replay under day dependence: pos net tiered -0.338: cluster_id [-0.559,-0.123] (reproduces claim's
  [-0.547,-0.129] up to MC noise) vs entry day pairs [-0.706,-0.018], CR1-t [-0.708,+0.033], wild-t [-0.702,+0.034] p=0.068.
  pos net tiered+slip -0.447: entry day [-0.815,-0.128] / CR1 [-0.816,-0.077], p=0.011. pos gross -0.122 day [-0.490,+0.197].
- T3 leave-one-entry-day-out: mean gross ranges -0.204..-0.013 (dropping 2026-04-22, 46 trades, day mean -2.16%, -> -0.013);
  net tiered ranges -0.414..-0.219 (always < 0). Gross sign is carried by a few days (04-22, 05-05, 05-04 down; 04-29 up).

## VERDICT: WEAKENED (directionally right; quoted precision does not survive the right dependence structure)
1. All claimed numbers reproduce exactly (re-ran f2_a -> f2_b -> f2_e -> f2_e_check; outputs byte-identical).
2. Main defect = CI method / effective N. cluster_id (same symbol+direction within 30 min) ignores cross-symbol same-day
   co-movement (same-batch different-symbol corr +0.215; entry-day ICC 0.12, ~29 trades/day). For "edge" as an out-of-sample
   property, market days are the sampling unit -> entry-day clustering is the defensible spec, not just a stress test.
   SE vs iid: 2.16x (day) vs 1.33x (F2) => F2's CIs ~1.6x too narrow; N_eff ~185, not 489-595.
3. Gross: no evidence of edge under every spec. Day-clustered CI ~[-0.51, +0.26] (CR1/wild); sign flips under day-weighting
   (+0.051) and in live_insert rows (+0.071); dropping the single worst day (04-22) gives -0.013.
4. Net after IBIE costs: negative point estimate under every spec. Under day clustering:
   - Tiered (comm+tax+FX) @EUR 2,000: -0.335, CI ~[-0.72, +0.05], WCR two-sided p 0.085 (position-level 0.068); one-sided
     P(net>0) ~0.02-0.03 -> FRAGILE, the claimed [-0.558, -0.109] is too narrow.
   - Survive: Tiered+slip -0.444 [-0.83,-0.06] p 0.020; Fixed -0.420 [-0.81,-0.03] p 0.029; recorded -0.633 [-1.03,-0.26]
     p 0.003; p - p* -0.133 [-0.233,-0.030]; actual-size tickets (EUR ~1,100; EUR 1,000 run) -0.425 [-0.81,-0.08].
   - EUR 2,000 ticket is ~1.8x the bot's actual median ticket (EUR 1,106) -> favourable to the strategy; conclusion holds
     under realistic sizing. Cheapest bound (EUR 5k Tiered, NO slippage/tax/FX, 0.111% RT): P(net>0)=0.09 day-clustered —
     an extreme that drops measured costs, not a reason to doubt the direction.
   - ISO-week clustering (G=6) widens everything to include 0 -> reported once, unreliable, kept out of the verdict.
5. Break-even win rate (0.63/0.68 vs 0.50) reproduces but is algebraically the same test as mean(net)>0 (identity with
   z = exact-zero share 1%) -> not independent corroboration. B2 uses all 892 incl. JP while B3 excludes JP (immaterial).
6. Subgroups: "futures had the only positive gross point estimate" is literally false — US-listed stocks +0.007 (F2 B3) /
   +0.014 (E1); by portfolio CARVER +0.256 and CON +0.101; shorts +0.097. Rounding-level for US, but the substantive points:
   no market or portfolio has a significant positive gross mean after Holm (min Holm p 0.48 markets; CARVER p 0.31 raw);
   after tiered+slip costs (day-clustered, Holm) only HYBRID (0.023) and MAX (0.002) are SHOWN net-negative; CVR, CON, SMT
   are inconclusive. CARVER's net-tiered +0.074 point estimate is noise under multiplicity, NOT a candidate edge.

Corrected claim: "No evidence of a gross edge: mean -0.127%/trade, day-clustered 95% CI ~[-0.51,+0.26] (N_eff ~185 because of
same-day cross-symbol dependence, not 595); the sign flips under day-weighting (+0.05). After IBIE costs the net is negative
under every spec and significant under day clustering for Tiered+slip (-0.44), Fixed (-0.42), recorded (-0.63) and
actual-size tickets; Tiered commission-only at EUR 2,000 is borderline (CI ~[-0.72,+0.05], one-sided p ~0.03). Per portfolio
only HYBRID and MAX are shown net-negative; CVR/CON/SMT are inconclusive; no subgroup has a significant positive gross edge."

Files: recon/work/verify/F2_costs/stats_breakeven/{v_stats.py, v_stats_output.txt, v_stats2.py, v_stats2_output.txt,
v_helpers.py, f2_*_output.txt (re-run), orig/ (pristine copies + F2 outputs)}.

Guardrail: git -C "<repo>" status --porcelain run at the end -> EMPTY (repo untouched; f2_a imported src.core.commission with -B, no __pycache__ left).
