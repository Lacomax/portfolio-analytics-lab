# verify F2_costs — micro-futures lumpiness claim (lens: STATISTICS, adversarial)

Claim (F2_costs Part D/E): one contract as % of EUR 10K annual vol (1y realized, prices 2026-10-21): MES 44% (EUR 34.7K, 3.5x),
M2K 22%, MYM 30%, MCL 48%, ZN 39%, MNQ 105%, MGC 106%, M6E 6.6%, micro 10Y 6.0% (ZN-derived). DD<10% => ~6% vol budget
= EUR 37.8/day -> zero contracts of any listed micro fit; 4-6 instrument book rounds to 0 everywhere; at 10% only 1 M6E or
1 micro 10Y fits; only NES/QRTY/QNDX (4.4-5.3%) fit 1 contract at 6% (multipliers secondary, KID unverified).

Work dir: recon/work/verify/F2_costs/microfut_stats/  (pristine copies of F2 outputs in ./orig/)
Python: "C:/Users/user/anaconda3/envs/tradebot/python.exe" -B <script>, run from the work dir. Data: recon/data/ohlcv (read-only).

## Log
- Copied f2_d_micro_futures.py, f2_e_sensitivity.py, f2_common.py unchanged (md5 checked) + original outputs to orig/.

## Step 1 — exact re-run (DONE)
- `cd microfut_stats && tradebot python -B f2_d_micro_futures.py > f2_d_micro_futures_output.txt` (exit 0) and
  `... -B f2_e_sensitivity.py > f2_e_sensitivity_output.txt` (exit 0): BOTH BYTE-IDENTICAL to F2's outputs (diff clean).
  Only stderr: pandas "invalid value encountered in log" = CL=F negative prices in 2020 (outside 1y/5y windows), same as F2.
- Data hygiene (peek_series.py): every series' last 252 returns span 2025-10-20 -> 2026-10-21 (366 cal days), no dup index,
  no NaN; zero returns ZN 6 / ZC 5 (tick discreteness, expected ~5). ES=F vs ^GSPC 1y sd ratio 1.0004 (roll days do not
  move index-future vol). 6E=F switches contract MONTHLY (serial months; low-volume days); ZN=F keeps the illiquid
  expiring contract to its last trading day (~3 weeks/quarter, volume 0.3K-35K vs ~1.5M) (peek_roll.py).

## Step 2 — statistics (vstats_microfut.py -> vstats_microfut_output.txt; vstats_addendum.py -> vstats_addendum_output.txt)
Cmd: `cd microfut_stats && "C:/Users/user/anaconda3/envs/tradebot/python.exe" -B vstats_microfut.py > vstats_microfut_output.txt`
     `... -B vstats_addendum.py > vstats_addendum_output.txt`  (both < 10 s, 1 process)
- S1 point estimates reproduce F2 exactly (MES 44.01, MNQ 105.38, M2K 22.42, MYM 30.06, MGC 105.57, 1OZ 10.56, MCL 48.45,
  ZN 39.18, M6E 6.61, 10Y 6.01 [Dmod 5.7/6.2/6.7: 6.54/6.01/5.56], NES 4.40, QRTY 4.48, QNDX 5.27, QSPX 8.80, NNQ 10.54).
- S2 effective N of the 1y variance (kurtosis + Bartlett ACF of r^2, 10 lags): 6E 119, ZN 211, ES 139, NQ 118, RTY 184,
  YM 174, GC 38, CL 41 (of 252) -> sd relative 95% half-width 9.6% (ZN) .. 12.7% (6E) .. 22% (GC/CL).
- S3 stationary block bootstrap, joint across series, B=2000, seed 20261022, L=20 (r^2 ACF small but 6E/CL/ETH sum 0.6-1.0;
  L=5/10/40 give the same answer within 0.04):
    10Y 6.01% [5.32, 6.58] P(fit@6%) 0.49 (Dmod 5.7: 0.07, 6.7: 0.94, Dmod~U(5.7,6.7): 0.50)
    M6E 6.61% [5.71, 7.61] P 0.12 ; 1OZ 10.56% [8.34, 13.00] P(fit@10%) 0.36
    P(ANY F2-listed contract fits @6%) = 0.545 (driven by 10Y) -> "zero contracts fit" holds in only ~45% of resamples.
    Budget sensitivity P(any listed fits): 5.0% 0.009 | 5.4% 0.07 | 6.0% 0.55 | 6.4% 0.85 | 7.0% 0.998.
    Big contracts: CI lower bounds MES 39.3, MNQ 91.5, M2K 19.6, MYM 27.0, MGC 83.4, MCL 34.2, ZN 34.7 -> never fit (P=0).
    E3: NES [3.93,4.86], QRTY [3.93,4.93], QNDX [4.57,5.98] -> P(fit@6%) 1.00/1.00/0.98; at 4.5% budget NES 0.69, QRTY 0.54.
    Analytic N_eff CI agrees with bootstrap (6E 6.61 x [0.873,1.127] = [5.77,7.45] vs [5.71,7.61]).
- S4 alternative specs (pct of acct vol, 1 contract); fit@6% iff <= 6:
    10Y: 1y 6.01 | 2y 6.91 | 3y 7.75 | 5y 9.21 | 10y 7.82 | EWMA.94 6.28 | .97 6.39 | Yang-Zhang 6.99 | weekly 1y 4.94 | weekly 2y 6.18
         | roll-days excluded 5.96 | illiquid-days excluded 5.95 | MAD 6.09 -> 3/12 fair specs fit (weekly 1y, no-roll, liquid).
    M6E: 6.47-9.71 across 12 fair specs -> 0/12 fit; MAD 5.71 (lower bound only). 1OZ: 6.28-11.63; fits @10% in 7/12 fair specs.
    NES 11/12, QRTY 12/12, QNDX 10/12 fit@6% (QNDX 5y 6.18, 10y 6.06 fail). Big contracts: no spec within 3x of 6%.
    Variance ratios VR(21): ES 0.81/0.78 (1y/5y), ZN 0.77/0.89, GC 0.80/0.81, 6E 1.13/0.89; iid SE 0.32 (1y), 0.14 (5y).
    Monthly-horizon annualisation: 10Y 1y 6.01 -> 5.26 (fits), M6E 6.61 -> 7.03 (does not).
- S5 budget grid (1y): 4.2%: MET, MCD | 4.5%: +NES, QRTY, MZC | 5.0%: +M6A, M6B | 5.4%: +QNDX | 6.0%: +MJY |
  6.4%: +10Y | 7.0%: +M6E | 8%: +MZW. (5y: 6.0%: NES, QRTY, MET, MCD, MZC only.)
- S6 rolling history (month-end 1y windows 2006-01..2026-10, today's notional): share of windows where 1 contract fits @6%:
  M6E 0.00 (min 6.21%; today's 1y vol is at the 2nd percentile), 10Y 0.22 (Dmod fixed 6.2 overstates bp vol in the
  low-yield era -> lower bound), 1OZ 0.48, NES 0.61, QNDX 0.68, QRTY 0.69 (from 2018), MES/M2K 0.00, MCD 0.80, M6A 0.39,
  M6B 0.44, MJY 0.33, MZC 0.51, MET 1.00 (from 2022). Effective sample ~20 independent years (ETH ~4).
- S7 corr(EURUSD ret, 10y yield chg) 1y = -0.35 [SB 95% -0.46, -0.23] (5y -0.32): 1 M6E + 1 micro 10Y book = 7.2% (long
  EUR & long yield) or 10.4% (opposite signs), not 8.9% (F2 E4 rho=0). Claim's "or" is safe; E4's "+ ... 8.9%" is not.
  D2 knife-edge: N=4 rho=0 @6% 10Y fractional 0.499 -> P(rounds to 1) 0.50; other cells robust 0 (P <= 0.004).
- Addendum (C) smallest 1-contract books: k=3 MET+MCD+MZC 5.38% (rho 0; empirical corr median-sign 5.36%) fits 6%;
  k=4 best 6.95% (rho 0; median-sign 6.77%) does not -> at 6% at most 3 tiny contracts (consistent with verify_R3_granularity).

## Counter-evidence to "Only E-nano or Spot-Quoted index contracts fit one contract at 6%"
Same F2 formula, same window/prices: MET (0.1 ETH, ETH=F) 1.40% [1.15,1.64], MCD (CAD 10K, 6C=F) 2.76% [2.49,3.05],
M6A (AUD 10K) 4.76% [4.05,5.50], M6B (GBP 6,250) 4.54% [4.07,5.03], MZC (500 bu, ZC=F/100) 4.40% [3.71,5.02]: P(fit@6%)=1.00
each; MJY 5.80% (P 0.67). MET is in the bot's own universe (MET-FUT) and F2's own fee table; 6A/6B/6C/6J are in the bot
universe as full-size futures. Micro sizes = CME 1/10 of standard (MZC from verify_R3_granularity web check). PRIIPs-KID
availability unverified for these too (symmetric with NES/QRTY). Dmod for 10Y not testable without ^TNX (not fetched).

## Verdict: WEAKENED (reran = true)
Robust: MES/MNQ/M2K/MYM/MGC/MCL/ZN are >=3x the 6% budget under every spec (lowest: M2K EWMA.97 18.5%; 1y: 3.7-17.6x), CI and 20y of history; no diversified
(4+) micro book fits at ~6%. Fragile/overstated: (1) "zero contracts of any listed micro fit" at 6% is a coin flip
(10Y 6.01% vs 6.00%; bootstrap P(any fits) 0.55; flips with Dmod 6.7, roll-day exclusion, weekly or monthly-horizon vol);
it is robust only for budgets <= ~5.4% (P(any) <= 0.07) -- e.g. the rf=0 band 4.2-5.4% that applies to idle IBIE cash.
(2) "rounds to 0 everywhere" is 50/50 in the N=4, rho=0 cell. (3) "at 10% only M6E or 10Y" ignores 1OZ (fits @10% in 7/12
specs; 1y gold vol is at the 95th pct of history). (4) "Only E-nano/Spot-Quoted fit at 6%" is false: MET, MCD, M6A, M6B,
MZC (and MJY ~2/3) fit with P=1.00. (5) The 1y window is lenient for M6E (2nd pct of history; never fit since 2006).

## Evidence ranking for the 10Y flip (post-review)
- PRIMARY: bootstrap P(fit@6%) ~0.49 (CI 5.32-6.58%); Dmod sweep inside F2's own 5.7-6.7 range (5.56% at 6.7);
  budget grid inside the verified 5.1-6.4% band (P(any listed fits) 0.07 at 5.4%, 0.85 at 6.4%).
- WEAK support only: weekly 1y 4.94% (52 obs, ~+-20% relative CI); monthly-horizon VR adj (VR21 0.77, SE 0.32, not
  distinguishable from 1; also basis mismatch with the iid-daily MC that produced the 6% budget); roll exclusion 5.96%
  (0.7% margin). "3/12 specs flip" is descriptive -- several near-boundary specs cross by noise alone.
- Window choice cuts both ways: 1y is lenient for M6E (2nd pct of history), 10Y, NES/QNDX; harsh for 1OZ (95th pct).
  -> no sign of cherry-picking by F2; supports WEAKENED, not refuted.
- IBIE twist: in the rf=0 band 4.2-5.4% "zero listed micros fit" is robust (P(any) <= 0.07), but there NES/QRTY become
  coin flips (P 0.69/0.54 at 4.5%) and only MET and MCD fit robustly.
- Untested: Dmod (needs ^TNX, not fetched); PRIIPs KID for E-nano/Spot-Quoted AND for the counter-examples.
- Final guardrail: git -C <repo> status --porcelain -> empty (0 lines).
