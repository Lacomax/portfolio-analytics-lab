# verify_R3_maxdd_stats — adversarial check of R3 "DD<10% forces vol 4-6% => ~4-6%/yr; 15-25%/yr incompatible"
Lens: STATISTICS (re-run; effective N; autocorrelation; multiple testing; CI method; alternative specifications).
Started 2026-10-22 ~21:16 local. Work dir: recon/work/verify/R3_evidence/maxdd_stats/
(separate from the data-integrity verifier's recon/work/verify/R3_evidence/maxdd/).

## Claim under test (R3_evidence sec. 3)
- t4 model, P(maxDD<10%, 5y): S0.7 = 0.77 @6% vol, 0.42 @8%, 0.16 @10%; S0.5 = 0.68 @6%; Gauss & vol-regime within ~0.03; max SE 0.005.
- Target table (mc_targets.py, seed 13): 15% @ S1.0 -> vol 13.0%, median 5y maxDD 15.6%, P(<10%) 0.05; 15% @ S0.7 median 25%;
  20-25% @ S1.0 median 21-27%.
- Reading: realistic net S 0.5-0.7 + DD<10% (P~0.7-0.8 over 5y) => vol ~4-6% => ~4-6%/yr total (excess 2-4% + ~2% cash).

## Log
- Copied mc_maxdd.py / mc_targets.py (md5 identical: 667b9b0f..., a8ff3d85...) + original outputs as orig_*.

### Step 1 — exact re-runs (DONE)
- `cd work/verify/R3_evidence/maxdd_stats && "C:/Users/user/anaconda3/envs/tradebot/python.exe" -I mc_maxdd.py --paths 10000 --seed 7 --rf 0.02 --thr 0.10`
  (311 s, numpy 2.4.4) -> stdout identical to R3's (excluding the 'saved' line) and mc_maxdd_results.csv BYTE-IDENTICAL (cmp).
- `"...tradebot/python.exe" mc_targets.py` (seed 13, 45 s) -> stdout byte-identical (TARGETS_IDENTICAL).

### Step 2 — cheap checks on R3 outputs (cheap_checks.py -> cheap_checks_stdout.txt, 30 s)
- "Gauss and vol-regime within ~0.03": max |P diff| over all 90 cells = 0.045 (11/90 cells > 0.03; e.g. 5y S0 vol6%:
  0.361 gauss vs 0.404 t4reg; 10y S1.0 vol6%: 0.753 vs 0.708). Headline cells (5y, S0.5/0.7, vol 6/8/10%) max 0.033.
  => true for the headline cells, slightly understated overall. Immaterial.
- Wilson 95% CIs (n=10,000): S0.7@6% 0.768 [0.759,0.776]; @8% 0.416 [0.406,0.426]; @10% 0.163 [0.156,0.171];
  S0.5@6% 0.677 [0.668,0.686]. Zero cells: Clopper-Pearson upper 0.00037. Wald SE 0.005 max is correct.
- Exact replay of mc_targets (seed 13) -> 15% @ S1.0: median 5y maxDD 15.57% (bootstrap & order-stat 95% CI 15.45-15.69%),
  P(<10%) 0.054 [0.050, 0.059]. 15% @ S0.7: median 25.1% [24.9, 25.3], P(<10%) 0.0002.
- Effective N: 10,000 independent paths/cell; horizons 3/5/10y are nested prefixes of the same paths (not independent across
  horizons); cells use sequential draws of one RNG stream (independent across cells). No multiple-testing issue: the grid is
  descriptive, not a search over hypotheses; t4 was the headline but the variants agree in the headline cells.
- Vol band from R3's own t4 5y grid (linear interp on 2pp grid): P=0.80/0.75/0.70 -> S0.5: 5.1/5.5/5.8% vol (total 4.6-4.9%);
  S0.7: 5.7/6.1/6.4% vol (total 6.0-6.5%). => "vol ~4-6%" is a little low at the top (5.1-6.4%); total "~4-6%" is really ~4.6-6.5%.

### Step 3 — Grossman-Zhou bound check (gz_check.py -> gz_check_stdout.txt, 10 s; 2,000 paths x 40y, growth over yrs 10-40)
- Policy: portfolio vol_t = S * (1 - (1-F) M_t/W_t) (Kelly on the cushion), decided on yesterday's close.
- rf = 0, Gaussian: simulated long-run excess log growth 2.54% (S0.7,F0.10) / 5.21% (S1.0,F0.10) / 10.37% (S1.0,F0.20)
  vs analytic F*S^2/2 = 2.45% / 5.00% / 10.0%  -> bound VERIFIED (small discretisation/MC excess). Max DD never > F.
- NOMINAL floor with rf = 2% (cash interest refills the cushion): long-run growth 5.53% (S0.7) / 8.68% (S1.0) with max DD <= 9.7%
  (Gaussian). => with a nominal DD definition and 2% cash, a hard 10% floor still allows ~5.5% (S0.7) / ~8.7% (S1.0) total growth.
- t4 innovations, rf 0, S1.0 F0.10: daily gap risk breaches the floor (max DD 22.6%, P(maxDD<10%, 40y) = 0.90).
- Implication: 15%/yr total at a hard 10% DD floor would need F*S^2/2 ~ 13% (rf 0) -> S ~ 1.6, or roughly S ~ 1.4+ with the
  rf-refill effect. Path-dependent de-risking does NOT rescue 15%/yr at S <= 1.
- gz_needed_sharpe.py (Gaussian, rf 2%, NOMINAL 10% floor, 2,000 paths x 40y; 9 s): median 5y CAGR / long-run growth:
  S0.5 4.0%/3.9%, S0.7 5.7%/5.5%, S1.0 9.0%/8.7%, S1.2 12.0%/11.3%, S1.4 15.3%/14.4%, S1.6 19.7%/17.9%; P(maxDD<10%,5y)=1.000.
  => 15%/yr with a (hard) 10% DD needs true Sharpe ~1.4 even with optimal de-risking, costless daily rebalancing, no gaps.

### Step 4 — alternative specifications (sens_maxdd.py --paths 5000 --seed 2026 --rf 0.02 -> sens_stdout.txt, sens_results.csv,
### sens_gz_policy.csv; 143 s; CRN across cells within a block; max Wilson half-width 0.014)
- Base t4 daily, new seed: 5y P(<10%) S0.7@6% 0.766, S0.5@6% 0.676, S0.7@8% 0.422 (R3: 0.768/0.677/0.416) -> MC-stable.
  Targets 5y: 15%@S1.0 P 0.054 [0.048,0.060], median 15.6%; 15%@S0.7 median 24.9%; 20%@S1.0 21.5%; 25%@S1.0 27.1% -> reproduced.
- Vol at P(maxDD<10%)=0.75, 5y, S0.5 / S0.7 (total = rf + S*vol):
    base t4 daily 5.6 / 6.1% (4.8 / 6.3%)   | AR(1) -0.1, vol on daily rets 6.3 / 6.9% (5.2 / 6.8%)   | AR(1) +0.1 5.0 / 5.4%
    monthly normal 6.3 / 7.0% (sampling artefact +0.7-0.9pp vs daily) | monthly skew +0.5 6.7 / 7.5% | skew +1.0 7.0 / 8.0% |
    skew -1.0 5.7 / 6.1% | drought regime (40% of time at S -0.3, 2y spells) 5.1 / 5.2%.
  Skew effect vs the monthly baseline: +0.5 -> +0.4-0.5pp; +1.0 -> +0.7-1.0pp => daily-equivalent ~6.3-7.1% at skew +1.0.
  => across specs the S0.5-0.7 band is ~5.0-7.1% vol (total ~4.5-7.0%); none of the anti-claim specs pushes it clearly above 7%.
- Horizon (base t4): vol at P=0.75 for S0.5 / S0.7: 1y 9.5 / 10.1%; 2y 7.3 / 7.8%; 3y 6.4 / 7.0%; 5y 5.6 / 6.1%.
  Owner target 15% @ S1.0 (vol 13%): P(maxDD<10%) 1y 0.60 [0.58,0.61], 2y 0.32, 3y 0.17, 5y 0.054. 15% @ S0.7: 1y 0.19, 2y 0.03.
  => "incompatible" is a multi-year statement: a true-S1.0 strategy at 13% vol passes a 12-month DD<10% check 60% of the time
     but breaches 10% within 5y 95% of the time. For S <= 0.7 it fails even at 1y (P 0.19).
- Grossman-Zhou drawdown control (t4 daily, 5y, rf 2%, same innovations) vs constant vol:
    S0.7 F0.10: median CAGR 5.6%, P(<10%) 0.997  vs const 5% vol: 5.6%, 0.916; const 6%: 6.25%, 0.777
    S1.0 F0.10: 9.0%, 0.985 vs const 7%: 9.2%, 0.734
    S0.7 F0.15: 7.2%, 0.476 vs const ~7.3% vol at same CAGR: ~0.54 (GZ worse for the 10% threshold, better for 15%: 0.997)
    S1.0 F0.20: 15.4%, 0.002 vs const 13%: 15.3%, 0.048 ; S1.0 F0.26: 19.2%, 0.000
  => DD control buys near-certainty of DD<10% at ~the same ~4-6% return (S0.5-0.7), but does not raise the return at P~0.75
     and cannot reach 15% at S<=1.
- Definition check: in this parametrisation (daily arithmetic mean = target/252) the 5y median CAGR ~= the target
  (15% target @ S1.0 vol 13% -> median CAGR 15.3%; 6.2% @ S0.7 vol 6% -> 6.25%), so "target" ~ median CAGR; no hidden bias.
- needed_sharpe_constvol.py (t4, 10,000 paths/cell, seed 31, rf 2%, 12 s): 15% target with CONSTANT vol, P(maxDD<10%, 5y):
  S1.0 (vol 13%) 0.054 | S1.2 (10.8%) 0.251 | S1.4 (9.3%) 0.549 | S1.6 (8.1%) 0.788 | S1.8 (7.2%) 0.916 | S2.0 (6.5%) 0.966.
  => 15%/yr + DD<10% needs true net Sharpe ~1.4 (coin flip) to ~1.6 (P 0.79); GZ hard floor needs ~1.4 (Gaussian, costless).
- Sharpe (parameter) uncertainty, from R3's own t4 5y grid @6% vol: equal mix S0.3/S1.0 (mean 0.65) gives P = (0.565+0.869)/2 = 0.717
  vs ~0.745 at S0.65 -> P is concave in S, so uncertainty about S LOWERS P slightly (~0.03): strengthens the claim.

### Caveats on my own alternative specs
- Skew +1.0 = standardised gamma k=4, bounded below at -2 sigma per month (no month can lose more than 2 sigma): the truncated left
  tail drives much of its 7.0/8.0% result -> treat it as an UPPER bound of the anti-claim effect; the "daily-equivalent ~6.3-7.1%"
  (monthly skew effect added to the daily baseline) is a heuristic, not a computed number.
- Grossman-Zhou results assume costless DAILY rebalancing with no gaps beyond t4; R3's own cost model puts weekly vol trims at
  EUR 10K at 2-3%/yr. GZ is an upper bound (shows 15% needs S~1.4 even with optimal de-risking), not a practical improvement.
- git -C "<repo>" status --porcelain -> empty (0 lines) at 2026-10-22 after all runs.

### Step 5 — cash sensitivity rf = 0 (IBIE pays 0% on the first EUR 10K of idle cash)
- `cd .../maxdd_stats/rf0 && "...tradebot/python.exe" -I sens_maxdd.py --paths 5000 --seed 2026 --rf 0.0` (144 s) -> rf0/sens_stdout_rf0.txt
- 5y vol at P(maxDD<10%) = 0.80/0.75/0.70: S0.5 4.2/4.5/4.8% -> total 2.1-2.4%/yr; S0.7 4.8/5.1/5.4% -> total 3.3-3.8%/yr.
- 15% target @ S1.0 needs vol 15% at rf 0: P(maxDD<10%, 5y) 0.0096, median maxDD 18.9%.
- GZ F0.10 at rf 0: median 5y CAGR 1.6% (S0.5), 3.0% (S0.7), 5.9% (S1.0).
=> the "+~2% cash" leg needs a money-market UCITS ETF (as R3 says); without it totals fall to ~2-4%/yr and the DD-feasible
   vol band shrinks by ~1pp. Direction: strengthens "15% incompatible"; makes the "4-6%/yr" total optimistic.

## VERDICT: CONFIRMED (re-ran byte-identically; robust to alternative specs; minor precision corrections)
Corrected/tightened claim: constant vol, 5y, P 0.7-0.8, rf 2% via money-market ETF -> vol ~5.1-6.4% (not 4-6%), total ~4.6-6.5%/yr;
across alternative specs (AR +/-0.1, monthly skew -1..+1 [upper-bound heuristic], drought regimes) the band is ~5-7% vol;
horizon-dependent (3y 6.4-7.0%, 2y 7.3-7.8%, 1y 9.5-10.1%); rf 0 -> 4.2-5.4% vol, total 2-4%/yr. 15%/yr with DD<10% (5y)
needs true net S ~1.4 (P~0.55 constant vol, or GZ hard floor, costless) to ~1.6 (P 0.79); at S1.0 P = 0.054 [0.050, 0.059],
median 5y maxDD 15.6% [15.45, 15.69]; at S0.7 median 25.1%. At 1y a true-S1.0 strategy at 13% vol passes DD<10% 60% of
the time -> a 12-month paper pass does not validate a 15% target. Variant agreement <=0.033 in headline cells, up to 0.045 elsewhere.
