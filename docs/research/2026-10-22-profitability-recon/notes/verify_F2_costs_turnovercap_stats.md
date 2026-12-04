# verify_F2_costs_turnovercap_stats — adversarial STATISTICS check of the F2_costs turnover-cap / family-cost claim

Verifier lens: statistics (re-run; effective N, autocorrelation, multiple testing, CI method, alternative specs).
Started 2026-10-22 ~22:35 local. Status: COMPLETE. Verdict: WEAKENED (reran = true; direction robust, sub-numbers fragile).
(Other F2 verifiers: verify_F2_costs_di.md / _stats.md = break-even claim; _stats_turnover.md / _turnover_di.md = as-run
turnover + fee drag; _microfut_stats.md = lumpiness. THIS file = C4/C5/E4 turnover cap + family annual costs.)
Work dir: recon/work/verify/F2_costs/turnovercap_stats/ (orig/ = pristine copies of F2 scripts + outputs, md5 identical).
Python: "C:/Users/user/anaconda3/envs/tradebot/python.exe" -B. No DB access needed (C is pure arithmetic; E reads F2 parquet).

## Claim under test
Budget = 25% of a plausible 2.7-4.5%/yr edge = 0.68-1.12% of account/yr. Max RT/yr whole account: ETF Xetra EUR 5,000
8-13; EU stock EUR 2,000 Tiered 15-25 (Fixed 9-15); US EUR 2,000 Tiered USD-held 49-82 (auto-FX 26-44); MES 32-53.
Bot ~1,550 RT/yr per portfolio = 20-100x over. Families (% of EUR 10K/yr): ETF long/flat trend 0.13-0.43; ETF rotation
0.5/1/2 switches/mo 0.51/1.01/2.02 (+trims 1.34 Tiered / 1.82 Fixed); weekly micro-fut trend 0.6-0.9 (1.1-1.3 with data),
4x1-ct book ~160% of account vol; daily single-stock MR 6.6-56.

## Log
- Copied f2_c_ibie_model.py, f2_common.py, f2_e_sensitivity.py, f2_d_micro_futures.py (+ outputs) -> md5 identical.
- Code fact: the "~160% of account vol" for the 4x1-ct book = SIMPLE SUM of Part D one-contract vols
  (MES 44.01 + MGC 105.57 + M6E 6.61 + 10Y 6.01 = 162.2%) = rho=1 upper bound; rho=0 gives 114.7%.

## Step 1 — exact re-execution (DONE)
cd recon/work/verify/F2_costs/turnovercap_stats && "C:/Users/user/anaconda3/envs/tradebot/python.exe" -B f2_c_ibie_model.py > f2_c_ibie_model_output.txt
and -B f2_e_sensitivity.py > f2_e_sensitivity_output.txt (f2_common unchanged; E only READS F2's f2_b_trades_costed.parquet).
-> exit 0, stderr empty, BOTH outputs byte-identical to work/F2_costs (diff clean). C5 caps also reproduced by my own
re-implementation (vtc_grid.py V0): RT EUR 8.42/9.00/4.45/7.60/1.37/2.57/2.11 -> 8-13, 8-12, 15-25, 9-15, 49-82, 26-44, 32-53.

## Step 2 — alternative specifications (DONE): vtc_grid.py -> vtc_grid_output.txt (43 s, exit 0; only pandas warnings)
cmd: cd .../turnovercap_stats && "C:/Users/user/anaconda3/envs/tradebot/python.exe" -B vtc_grid.py > vtc_grid_output.txt
Structure of the claim: the C4/C5 RANGES come only from the edge anchor (0.25 x S x vol, S 0.5-0.7, vol 5.4-6.4). Every cost
input (half-spreads 3/4/1.5 bp, Tiered pass-through, US $100/share + $0.003/sh exchange fee, MES 1 tick/RT, EURUSD 1.17) is a
point ASSUMPTION with no band. No hypothesis test anywhere -> multiple testing N/A. Sampling uncertainty exists only in the
bot's turnover and in the family turnovers.

V1 budget rule / anchor. R3 defines S as NET Sharpe (R3_evidence.md l.11, l.198). F2 takes 25% of the NET edge (tight reading).
  25% of GROSS (c <= N/3): 0.90-1.49%; Carver speed limit 1/3 of gross (c <= N/2): 1.35-2.24%; R3's own family-table S 0.35-0.6
  with F2 rule: 0.47-0.96%. Grid envelope 0.47-2.24% -> caps x0.70 .. x1.99. Independent anchor: Carver absolute speed limit
  0.13 SR x vol 5.4-6.4 = 0.70-0.83%/yr, INSIDE F2's band (F2 band = 0.125-0.175 SR units) -> F2's budget is reasonable.
V2 measured adverse IB-paper slippage, bps/side (cluster boot by cluster_id, B=2000; simulated fills vs possibly stale Yahoo tick):
  US entry median 8.1 [0.0,14.3] (n=64), exit 3.7 [2.2,4.5] (n=57) -> 5.9/side (CI-hi avg 9.4); EU entry 10.5 [0,35.8] (n=53),
  exit 6.8 [1.7,12.0] (n=42) -> 8.6/side (CI-hi 23.9); EU MEANS 57.6/27.5 (fat tail). Futures ~1/side (n=29/24).
V3 caps at F2's budget under alternative cost specs (RT/yr, whole account):
  ETF 5k Tiered 8-13 -> 10-16 (hs 1.5bp) .. 6-10 (hs 6bp); Xetra 'standard' ETF fee (min EUR 0.90) 7-11.
  EU 2k Tiered 15-25 -> 19-31 (hs 2bp) .. 11-19 (hs 8bp or 3rd-party min 0.90); measured median slip 11-18; CI-hi 5-9.
  US 2k USD-held 49-82 -> 54-90 (exch fee 0) | 34-57 (hs 3bp) | 24-41 (hs 5bp) | 22-36 (measured median 5.9bp) | 15-25 (CI-hi)
     | 12-21 at the bot's p10 price $6 (26-43 at p25 $14; median $93 = F2). Spread = 44% of F2's EUR 1.37 RT -> most fragile cap.
  MES 32-53 -> 21-35 (2 ticks/RT) | 24-46 with CME L1 (EUR 15.9/yr) deducted | 31-51 at EURUSD 1.1236.
  Data: Xetra L1 1.95%/yr and US NBBO bundle 1.49%/yr EACH exceed the whole budget; NBBO waiver needs USD 30/mo commissions vs
  USD 3.7-6.1/mo at the US cap -> caps hold only with free/delayed data (Cboe EU / non-consolidated / Yahoo, as the bot used).
  EURUSD inconsistency inside F2: C 1.17, D 1.1236 (6E=F 2026-10-21), E 1.1714 -> <=4% on USD caps (immaterial).
V4 bot turnover (exports/trades.parquet; window own first entry .. global last exit 05-27 = F2 A2 basis; week-block bootstrap):
  per portfolio RT/yr: CON 1,184 [874,1,433], CVR 1,519 [1,067,1,957], MAX 1,561 [998,2,017], HYB 1,967 [1,374,2,434],
  SMT 1,969 [1,385,2,462]; lag-1 autocorr of daily counts +0.28..+0.38 (CON -0.06); only 6-7 weekly blocks -> crude CIs.
  Pooled 892/199 portfolio-days = 1,636 RT/yr [1,202, 1,947] (joint week bootstrap, 7 weeks). F2's 1,551 divides by the common
  41.94-d window x5 although HYB/MAX started 04-22 -> ~5% LOW (conservative for the claim). Portfolios share one scanner -> not
  5 independent observations.
  Ratio at F2 caps: US USD-held 19-32x, MES 29-48x, US auto-FX 35-60x, EU Tiered 62-103x, EU Fixed 103-172x, ETF 119-194x =>
  "20 to 100 times" UNDERSTATES the top (true span ~19-194x; notional basis 12-192x). Most generous cell of the whole grid
  (budget 2.24% / US RT EUR 1.25 = 179 RT/yr) vs the lowest portfolio CI bound 874 -> still ~5x over. DIRECTION ROBUST.
V5 weekly micro-futures trend, 1 contract, sides/yr on Yahoo continuous ES/GC/6E/ZN (22-24 full years; bootstrap over years):
  SMA40w L/S 6.3-8.5; SMA40w L/flat 3.1-4.3; TSMOM52w 3.6-6.4; EWMAC16/64 7.0-9.5; EWMAC32/128 2.7-5.4; EWMAC8/32 13.8-15.7.
  -> F2's 6-12 sides is inside the measured range for medium-speed rules. BUT: CME lists Micro 10-Year Yield futures as MONTHLY
  contracts ("Monthly contracts listed for 2 consecutive months", CBOT rule filing 21-245 / CME yield-futures course page) ->
  12 rolls/yr when continuously positioned, F2 used 4. Corrected 4-micro book: 0.74-1.14%/yr (F2 0.62-0.87); + L1 data
  1.22-1.61% (F2 1.10-1.34). E4 (1 M6E + 1 10Y): 0.39-0.50% (F2 0.25-0.36); + data 0.71-0.82% (F2 0.57-0.67).
V6 4x1 book vol: "~160%" = rho=1 SUM (162%). With empirical daily-return correlations (10Y ~ -ZN): all-long 99-127%,
  worst sign combo 104-130%, rho=0 93-115% (1y/5y windows x 1y/5y vols). Conclusion (>> 6-20% vol budget) unchanged.
  E4 book: F2 8.9% (rho 0, 1y vols) -> 7.2-11.1% all-long, 10.2-15.5% opposite signs.
V7 families: daily MR 6.6-56% assumes 100% slot occupancy + 1-2 d holds. At ~3.3 d holds (measured RSI2/IBS avg) and 25-50%
  occupancy US costs 1.0-2.0%/yr (0.66% at 5 d / 25%), overlapping the budget; EU >= 2.2% in every cell; with measured US
  slippage US cells x~2.5 -> over. ETF long/flat trend 0.13-0.43% books the flat state as free 0% cash: + XEON legs + TER
  0.23-0.84%; or 0% cash with forgone r 1.9-2.45% -> 0.41-1.75% (flat 15-54%) => claim's range is a LOWER bound (agrees with
  verify_R3_costs_di 0.35-1.11%). ETF rotation 0.51/1.01/2.02 (+trims 1.34/1.82) = exact arithmetic of defined scenarios.

## Per-trade hurdle for daily MR (occupancy-free test; arithmetic on vtc_grid us_rt_eur)
Lower occupancy lowers exposure AND gross edge, so the %-of-account cost cells at 25-50% occupancy do not by themselves make MR
viable. F2's per-trade form (gross edge per RT >= 4 x RT cost): US EUR 3,000 USD-held RT EUR 1.757 -> >= 0.23%/trade at F2's
1.5 bp; ~EUR 4.40 RT -> >= ~0.59%/trade at the measured 5.9 bp/side. R3 literature row (single-stock RSI(2) 2015-26, net 10
bp/side CAGR -0.7%) says that bar is not cleared. => "not viable" survives; the 6.6% low end is not a lower bound across specs.

## Verdict: WEAKENED (reran: yes)
Reproduced byte-identically (C and E) + independent re-implementation of the C5 caps. Direction robust: no spec in the grid puts
the bot inside a cap (loosest cell 179 RT/yr vs the lowest portfolio CI bound 874 -> >= ~5x over); EU daily MR over budget in
every cell; 4x1 micro book far above any vol budget. Weakened because (a) the ranges reflect only the edge anchor while every
cost input is a point assumption -- plausible alternatives move each cap ~x0.5-x2 (US USD-held ~22-90; EU Tiered ~11-31; ETF 5k
~6-16; MES ~21-53), budget rule alone x0.70-x1.99; stress cases (US $6/share, CI-high slippage) go lower; (b) concrete errors:
10Y micro yield futures are MONTHLY (12 rolls, not 4) -> micro-futures family 0.74-1.14% (1.22-1.61% with data), E4 0.39-0.50%
(0.71-0.82% with data); "~160%" book vol is the rho=1 sum (empirical 99-130%); "20-100x" spans really ~19-194x; ETF trend
0.13-0.43% omits the flat-state cost (0.23-0.84% with XEON); F2's 1,551 RT/yr is ~5% low (pooled 1,636 [1,202, 1,947]).
Repo: git -C "<repo>" status --porcelain -> 0 lines (clean), run at the end of this verification.
