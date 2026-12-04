# verify_F2_costs_turnovercap_di — adversarial data-integrity check of the F2_costs TURNOVER-CAP claim

Verifier lens: data-integrity (re-execute, input consistency, windows, labels, alternative specs). Started 2026-10-22 ~22:35.
Work dir: recon/work/verify/F2_costs/turnovercap_di/ (orig/ = untouched copies of F2 scripts + outputs).
(Other verifiers in verify/F2_costs/: rerun/, stats*/, turnover_di/ belong to OTHER claims/agents; not touched.)
Python: "C:/Users/user/anaconda3/envs/tradebot/python.exe" -B.

## Claim under test
Cost budget = 25% of a 2.7-4.5%/yr edge = 0.68-1.12%/yr. Max RT/yr whole account: ETF Xetra EUR 5,000 8-13; EU stock EUR 2,000
Tiered 15-25 (Fixed 9-15); US EUR 2,000 Tiered USD-held 49-82 (auto-FX 26-44); MES 32-53. Bot ~1,550 RT/yr/portfolio = 20-100x over.
Families: ETF trend 0.13-0.43%; ETF rotation 0.5/1/2 sw/mo 0.51/1.01/2.02% (+trims 1.34 T / 1.82 F); weekly micro-fut trend
0.6-0.9% (1.1-1.3% w/ data); 4x1-contract book ~160% of account vol; daily single-stock MR 6.6-56%.

## Step 1 — exact re-execution (DONE)
- cp f2_c_ibie_model.py, f2_common.py, f2_e_sensitivity.py (md5 identical to work/F2_costs) into turnovercap_di/; NO edits.
  f2_c is pure arithmetic (imports only constants/functions from f2_common, reads no data, writes nothing).
  f2_e only READS work/F2_costs/f2_b_trades_costed.parquet + exports/partial_legs.parquet + ohlcv (no writes).
- Cmd: cd turnovercap_di && python -B f2_c_ibie_model.py > f2_c_ibie_model_output.txt ; python -B f2_e_sensitivity.py > f2_e_sensitivity_output.txt
- Result: both outputs BYTE-IDENTICAL to F2's (md5 efe36615... C; 9d57a5c6... E); stderr empty; exit 0.
  Every number in the claim is transcribed correctly from C4/C5/E4 (rounding only: 0.25*4.5 = 1.125 printed "1.12").

## Step 2 — independent checks (DONE): turnovercap_di/di_turnover_checks.py -> di_turnover_checks_output.txt
Cmd: cd turnovercap_di && "C:/Users/user/anaconda3/envs/tradebot/python.exe" -B di_turnover_checks.py > di_turnover_checks_output.txt
(reuses F2's own f2_common cost functions unchanged; only inputs varied; stderr empty)
- S1 caps recomputed exactly (unrounded): ETF T 8.0-13.4, ETF F 7.5-12.5, EU T 15.2-25.3, EU F 8.9-14.8, US USD-held 49.3-82.2,
  US auto-FX 26.3-43.8, MES 32.0-53.3. Bot multiples: US 19-32x, MES 29-49x, EU Tiered 61-102x, EU Fixed 105-175x,
  ETF 5,000 116-207x -> "20 to 100 times over" UNDERSTATES the top end (true span ~19-207x).
- S2 EURUSD: F2 C/E use 1.17/1.1714 = the 6E=F MEAN over the 2026-04-15..05-27 trade window (1.1714). Current 6E=F 2026-10-21 =
  1.1236 (F2 part D's own value; last 20d mean 1.1257). Forward-looking model should use ~1.12: caps change x0.96 (MES 30.7-51.2)
  to x0.98-0.99 (US); EUR venues unchanged. Immaterial, but an input inconsistency across parts C/D/E.
- S2 spreads (ASSUMED half-spreads 3/4/1.5 bp; MES 1 tick/RT): with F2 part A's MEASURED IB-paper adverse fills (US ~6 bp/side,
  EU ~7.25, ETF 4.4; MES 2 ticks/RT) caps drop: US USD-held 21-35 (x0.43), US auto-FX 15-26 (x0.59), MES 21-35 (x0.66),
  EU T 12-20 (x0.77), ETF 7-11 (x0.86). Lower spreads (US 0.5/EU 2/ETF 1.5) raise US to 70-116 (x1.41). => the US cap is the
  most fragile (spread ~44% of its RT cost). Measured IB-paper slippage is vs a possibly delayed Yahoo reference -> upper-ish bound.
- S2 edge anchor: R3's own family Sharpe 0.35-0.4 (verify_R3_maxdd_vol input check: excess ~1.8-2.5%) -> budget 0.45-0.63% ->
  all caps x0.67. If the 2.7-4.5% is read as NET excess (R3 says "net Sharpe"), costs <= 25% of GROSS => budget 0.90-1.50% ->
  caps x1.33. Joint envelope e.g. EU T 10-34, US USD-held 33-110, MES 21-71, ETF 5,000 5-18 RT/yr. Order of magnitude holds.
- S3 ETF long/flat trend: F2's 0.13-0.43% counts only the risky legs (flat = idle cash at 0%; IBIE pays 0% on first EUR 10K).
  verify_R3_costs_di (cited by F2 as its turnover source) flagged exactly this omission for R3. Including the flat state
  (cheapest of XEON parking legs+0.10% TER, or forgone rf 1.90-2.45% x flat 15-54%): 0.23-0.84%/yr (idle-cash route 0.41-1.76%).
  => F2 trend number understated ~1.8-2x; still mostly inside the 0.68-1.12% budget (Fixed 1.35 RT/sl: 0.72-0.84% borderline).
- S4 "4x1 book ~160% of account vol" = SIMPLE SUM of standalone 1y vols (44.0+105.6+6.6+6.0 = 162.2, i.e. rho=1).
  With actual daily correlations (ES/GC/6E/ZN Yahoo continuous, inner-joined, 0 dup dates), all 8 sign combos:
  1y 100-131% (median 113; RSS 115); 5y 86-104% (median 92; RSS 93); 1y MAD-robust (gold crash 2026-01-30) RSS 91%.
  => "~160%" overstated by ~25-75%; the true figure is ~90-130%. Conclusion (15-20x the ~6% vol budget) unchanged.
- S5 measured weekly-trend turnover (contract sides/yr, 1 ct, Friday closes, 9 rules x 4 instruments): median 6.6 (2006-26) /
  5.6 (last 5y); range 0-19; 17%/11% of cells > 12 (fast long/short close-vs-SMA10w: 14-19). => F2's 6-12 is a fair central
  range; only fast rules exceed it.
- S6 bot turnover (exports/trades.parquet, 892 rows, 892 unique ids, 0 duplicate (portfolio,symbol,entry,exit,shares), 5 portfolios,
  no IB_LIVE): F2's 1,551 RT/yr/portfolio divides by a COMMON 41.94-d window although HYBRID/MAX started 2026-04-22 (34.8 d) and
  CON 04-17 (39.7 d). Own windows: 1,685 RT/yr/portfolio pooled (CON 1,222 .. HYB 2,032); counting the 157 partial-exit legs as
  half-RTs: 1,833. => "about 1,550" UNDERSTATES as-run turnover by ~9-18% (direction strengthens the claim).
  Entries on 30 of 43 calendar days (28 weekdays); longest entry gaps 41-70 h = weekends/holidays -> no hidden outage distortion.

## Step 3 — micro 10Y roll frequency (DONE): turnovercap_di/di_rolls_10y.py -> di_rolls_10y_output.txt
- Source (kind=research): CME education page "Yield futures overview" (cmegroup.com/education/courses/understanding-micro-futures-
  contracts-at-cme-group/micro-rates-products/yield-futures-overview): "At any given time, the nearest two monthly contracts will
  be listed... Contracts cease trading at 3 p.m. ET on the last business day of the contract month"; CBOT rulebook ch. 82
  (82102.F terminate on last business day of the delivery month); tick 0.001 = USD 1, DV01 USD 10 (F2's tick value is right).
  => micro 10Y yield futures are MONTHLY; F2's rolls dict {"10Y": 4} is wrong (12/yr if held continuously).
- Recomputed with F2's own formula: (ii) 4-micro weekly trend 0.66-1.01% (+data 1.14-1.49%) at EURUSD 1.17; 0.69-1.05%
  (+data 1.18-1.55%) at 1.1236 [lower end = hold to cash expiry + re-enter; upper = calendar-roll 24 trades]. Claim: 0.6-0.9%
  (1.1-1.3% w/ data). E4 M6E+10Y: 0.29-0.52% (+data 0.60-0.85%) vs F2 0.25-0.36% (0.57-0.67%).
  => +0.04..+0.18 pt/yr; the weekly-micro family moves from "OK/borderline" to "borderline/over" vs the 0.68-1.12% budget.

## Step 4 — idle-cash drag applied symmetrically (DONE): turnovercap_di/di_idle_cash.py -> di_idle_cash_output.txt
F2's C3 discloses "0% on the first EUR 10K" but folds it into NO C4 family row. Drag vs an rf-earning backtest = rf x idle share:
- ETF long/flat trend: +0.10-0.41 pt (XEON legs+TER) or +0.29-1.32 pt (idle, flat 15-54%).
- Futures: collateral ~100% idle. 4-micro book: indicative margin EUR 5,894 = 59% of account -> nothing parkable -> +1.90-2.45 pt.
  E4 M6E+10Y: margin EUR 1,025 = 10%; keeping 2-3x margin as cash and parking the rest in XEON -> +0.57-0.91 pt/yr (idle: 1.90-2.45).
- ETF rotation (always invested) ~0. => With the caveat applied evenly, rotation <= 1 switch/mo and ETF trend (with XEON) remain the
  cheapest families; the futures families lose more than ETF trend, not less.

## Verdict: WEAKENED (reran = true)
Both cited scripts reproduce byte-identically and every figure is transcribed correctly; the headline (bot 20-200x over any cap;
daily single-stock MR not viable; slow ETF families fit) survives every alternative spec. But several stated sub-figures are wrong
for concrete, checkable reasons:
1. "4x1 book ~160% of account vol" = simple SUM of standalone vols (rho=1); F2's own E4 uses RSS (rho=0) for the 2-contract book.
   Real correlations: 86-131% (1y/5y, all sign combos; MAD-robust RSS 91%). Conclusion (15-20x the vol budget) unchanged.
2. Micro 10Y yield futures are MONTHLY (CME), not 4 rolls/yr: weekly micro trend 0.66-1.05% (+data 1.14-1.55%) vs claimed 0.6-0.9
   (1.1-1.3); E4 0.29-0.52% (+data 0.60-0.85%).
3. ETF trend 0.13-0.43% omits the flat state (cited upstream verifier flagged exactly this): 0.23-0.84% with XEON.
   Same caveat hits futures harder (+0.6-2.45 pt idle collateral).
4. Bot turnover understated (common window): own windows 1,685 RT/yr/portfolio (1,222-2,032), 1,833 incl. partial legs; multiples on
   instruments the bot traded ~19-175x (US..EU Fixed), 116-207x vs ETF 5,000 tickets. Strengthens the claim.
5. Caps are input-fragile: US USD-held 49-82 -> 21-35 with measured IB-paper slippage (x0.43) or 70-116 with tighter spreads (x1.41);
   edge anchor with R3's own Sharpe 0.35-0.4 -> all caps x0.67 (net/3 reading x1.33, footnote only). EURUSD 1.17 is the Apr-May mean;
   6E=F now 1.1236 -> MES 31-51 (x0.96). Order of magnitude holds in every variant.
git -C "<repo>" status --porcelain -> 0 lines (clean), run 2026-10-22 at the end of this verification.
