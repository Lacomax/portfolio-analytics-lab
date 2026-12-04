# verify_R3_costs_di — adversarial check of R3 cost-model claim (part A + IBKR cash interest)
Lens: data-integrity (re-execute; label/number consistency; inputs vs sources; alternative specifications).
Started 2026-10-22 ~21:19 local. Work dir: recon/work/verify/R3_evidence/costs_di/
(part B futures granularity is being checked by another verifier in recon/work/verify/R3_evidence/granularity/).

## Claim under test
"At EUR 10K with IBKR Ireland, IBKR minimum commissions (EUR 1.25 Tiered + fees / EUR 3.00 Fixed) dominate annual
cost as a share of the account: B&H 0.07-0.10%/yr; monthly 6-sleeve trend 0.47-0.66%; 1 switch/month 0.9-1.0%;
2 switches/month 1.8-2.1%; weekly vol-target trims 2.2-3.3%; TOM 1.9-2.1%; RSI(2) 1.1-1.2%; IBS 8-8.7%.
IBKR pays 0% interest on the first EUR 10K of cash, so long/flat strategies need a money-market UCITS ETF (XEON)."

## Step 1 — re-run (DONE)
- cp work/R3_evidence/cost_model.py -> costs_di/cost_model.py (md5 0e8d81db2190c8ac1af7374241dd6ef2, identical).
- Ran: cd costs_di && "C:/Users/user/anaconda3/envs/tradebot/python.exe" -I cost_model.py > rerun_cost_model_stdout.txt
- exit 0, empty stderr, stdout byte-identical to original (md5 452924b11c42387513a7eb5c2f2d1dd6 both).
- Claim's rounded ranges vs exact output (Tiered/Fixed): B&H 0.07/0.10; trend 0.47/0.66; 1 switch 0.89/1.04 (claim
  "0.9-1.0" rounds the upper bound down); 2 switches 1.78/2.08; weekly trims 2.24/3.33; TOM 2.09/1.92; RSI2 1.22/1.12;
  IBS 8.70/8.00. All numbers transcribed correctly (only cosmetic rounding on the 1-switch row).

## Step 2 — source check (DONE, Exa web_fetch; WebFetch got HTTP 403)
- IBKR Ireland commissions page (fetched 2026-10-22): Germany Tiered 0.05% (<= EUR 50M/month), min EUR 1.25, max EUR 29.00,
  third-party = exchange + clearing + regulatory; Fixed IB SmartRouting 0.05%, min EUR 3.00, max None, third-party None.
  -> R3 commission inputs CONFIRMED. (Side note: Fixed min for FRACTIONAL-share orders is EUR 1.25; ETF eligibility unverified.)
- IBKR Ireland interest page: EUR 0 <= 10,000 -> 0%; > 10,000 -> 1.976% (BM - 0.5%); comparison tables "Rates as of
  September 18, 2026"; NAV < USD 100k -> rate proportional to NAV/100k. -> CONFIRMED. 1.976% is the rate PAID (BM-0.5),
  so IBKR EUR BM = 2.476%. A EUR 10K account earns ~0 on cash (even above 10K: 1.976% x ~0.12 NAV factor ~ 0.23%).
- IBKR Xetra (IBIS) fee page https://www.interactivebrokers.com/en/accounts/fees/IBIS-StkFees.php : ETF exchange fee lean
  0.0036% (no min, max 36), standard 0.0072% (min EUR 0.90, max 72), retail-via-best-execution waived; clearing EUR 0.02 +
  0.0008%; regulatory EUR 0.01. => Tiered pass-through per order: lean EUR 0.05 (V=500) .. 0.47 (V=10,000); standard 0.93..1.01.
  R3's flat EUR 0.70 lies inside [lean, standard]; too high for lean/retail small orders, too low for standard.
  Cross-check: smoney.lu worked table (Tiered EUR 1,000 -> 1.32; 10,000 -> 5.47) matches the lean formula.

## Step 3 — decomposition / scale / sensitivity / flat state (DONE)
Script: costs_di/cost_decomp.py ; cmd: cd costs_di && "C:/Users/user/anaconda3/envs/tradebot/python.exe" -I cost_decomp.py
Output: costs_di/cost_decomp_stdout.txt. Independent re-implementation: 0 mismatches vs the 16 original cells.
- Minimum binds only for order value < EUR 6,000 (Fixed) / < 2,500 (Tiered). It does NOT bind in 8 of 16 cells:
  TOM, RSI(2), IBS (both plans; EUR 10,000 orders) + rotation 1 & 2 switches under Tiered (EUR 3,333 orders).
  Those 8 include the most expensive cells (IBS 8-8.7, TOM 1.9-2.1, rot2 tiered 1.78). There the cost is 0.05% ad valorem
  (57-62%) + spread (34-38%) (+ exchange 8% Tiered): a turnover cost, not a minimum-commission cost.
- Share of each cell's cost caused by the minimum (min-excess = commission above 0.05% x V): >50% only in 3 of 16 cells
  (B&H Fixed 76%, trend Fixed 59%, weekly trims Fixed 86%); 16-47% in 5 more; 0% in 8.
- Scale test (order values x10 = EUR 100K account): TOM 1.92 -> 1.92 (Fixed), RSI2 1.12 -> 1.12, IBS 8.00 -> 8.00; only the
  Tiered EUR 29 cap lowers them (2.09->1.43, 1.22->0.84, 8.70->5.97). Small-order rows do fall (trims 3.33 -> 0.52, B&H 0.10 -> 0.02).
- Tiered pass-through sensitivity (flat 0 / 0.35 / 0.70 / 1.50 / Xetra lean / Xetra standard): trims 1.51/1.87/2.24/3.07/1.56/2.48;
  trend 0.35/0.41/0.47/0.62/0.36/0.51; B&H 0.05..0.09. With IBKR's own lean Xetra fees the Tiered lower bounds drop by ~25-30%
  for small-order rows (trims 2.24 -> 1.56, trend 0.47 -> 0.36, B&H 0.07 -> 0.05).
- Half-spread 1..6 bp (R3 uses 3-4): TOM 1.44-2.81, RSI2 0.84-1.64, IBS 6.0-11.7, rot2 1.30-2.40. Joint envelopes (plan x fee x hs):
  B&H 0.04-0.11, trend 0.26-0.72, rot1 0.48-1.24, rot2 0.96-2.48, trims 1.35-3.43, TOM 1.44-3.00, RSI2 0.84-1.75, IBS 6.0-12.5.
- Flat-state inconsistency (claim says long/flat needs XEON, but the table counts only 2 orders per round trip = flat in 0% cash).
  Shortfall vs a backtest where cash earns r for free = min(XEON legs + 0.10% TER drag, forgone r). r = 1.90% and 2.45%:
    trend (30% flat assumed): R3 0.47-0.66 -> all-in 0.75-1.26 (x1.5-1.9); XEON legs 0.25-0.57; net XEON gain -0.03..+0.46
    TOM (81% flat): R3 1.92-2.09 -> 3.44-3.78 (x1.7-1.8); XEON legs 1.44-1.61 ~= yield 1.46-1.90 -> XEON ~break-even
    RSI2 (89.5% flat): R3 1.12-1.22 -> 2.05-2.25 (x1.8); XEON clearly worth it (+0.67..+1.26)
    IBS (70% flat assumed): R3 8.0-8.7 -> 9.3-10.4 (x1.2); XEON legs 6.0-6.7 vs yield 1.3-1.7 -> XEON destroys value; stay in cash
  Break-even parking spell (Fixed, r 2.45%): V=1,667 -> 59 days; 3,333 -> 31 days; 10,000 -> 19 days.
  => "need XEON" is right for slow strategies (trend, RSI2) but wrong for IBS-style and ~neutral for TOM.

## Step 4 — measured round trips (DONE)
Script: costs_di/count_rules.py ; cmd: "C:/Users/user/anaconda3/envs/tradebot/python.exe" -I count_rules.py ; output count_rules_stdout.txt
Data: recon/data/ohlcv/benchmarks/SPY.parquet (1993-2026), SXR8.DE.parquet (2011-2026). 0 duplicate dates; SXR8.DE has 432
zero-range (H==L) bars -> IBS set to 0.5 (neutral) on those days.
- RSI2<10 & close>SMA200, exit close>SMA5: 8.1 RT/yr (SPY 93-26), 8.5 (SPY 10-26), 8.4 (SXR8); time in market 10.8-11.7%.
  -> R3's ~7 RT/yr slightly low; cost 1.30-1.36 (Fixed) / 1.41-1.48 (Tiered) instead of 1.12/1.22.
- IBS<0.2, exit IBS>0.8: 27.4-31.5 RT/yr (time in market 35-40%); IBS 1-day hold: 35.1-41.8 RT/yr (17.5-21.8%).
  -> R3's assumed ~50 RT/yr is high; measured cost 4.4-5.5% (exit>0.8) or 5.6-7.3% (1-day) vs claimed 8-8.7%.

## Step 5 — measured trend switching (DONE)
Script: costs_di/count_trend.py ; cmd: "C:/Users/user/anaconda3/envs/tradebot/python.exe" -I count_trend.py ; output count_trend_stdout.txt
10-month SMA long/flat on month-end closes, 14 series in recon/data/ohlcv/benchmarks (equity indices/ETFs, gold, UST, crude).
- RT per sleeve per year 0.68-1.35 (equity ETFs 0.70-0.88, Europe/Japan/gold ~0.9-1.17, bonds/crude 1.1-1.35); R3 assumed 1.5
  (upper end / above every series measured). Flat fraction 15-54% (equities 15-32%, bonds/crude 41-54%) -> 30% flat used in
  sec. 4 is a reasonable multi-asset mid-point. (Price indices ^GSPC/^STOXX50E/^FTSE/^N225 lack dividends -> flat a bit overstated.)
- cost_decomp.py sec. 6: trend at measured RT 0.7-1.35 = risky legs 0.22-0.59% + XEON legs 0.13-0.51% = 0.35-1.11% (Fixed 0.50-1.11,
  Tiered 0.35-0.77). => the two R3 errors (RT too high, XEON legs omitted) roughly cancel for this row; claim 0.47-0.66 sits inside.

## Verdict: WEAKENED (reran: yes)
All 16 cells reproduce byte-identically and the IBKR Ireland commission and interest inputs check out (0% on the first EUR 10K
is confirmed). The headline explanation does not hold. Minimum commissions bind only on orders below EUR 6,000 (Fixed) or
EUR 2,500 (Tiered). They cause more than half the cost in only 3 of 16 cells (B&H, trend and weekly trims, all Fixed). The
expensive rows (IBS, TOM, RSI(2), and rotation under Tiered) are driven by turnover: 0.05% plus the spread, the same % of the
account at EUR 100K under Fixed.
The IBS row uses an assumed 50 round trips/yr; SPY and SXR8 show 27-42, i.e. 4.4-7.3%/yr rather than 8-8.7%. RSI(2) is
slightly understated: 8.1-8.5 round trips/yr gives 1.30-1.48%.
The two halves of the claim conflict. The long/flat rows count only 2 orders per round trip, which means the flat state is
idle cash at 0%. The claim's own advice to use XEON adds orders, or else the overnight rate is forgone. Counting that
opportunity cost (measured against backtests where cash earns the overnight rate, so it is not commission): RSI(2) about
2.0-2.3%, TOM about 3.4-3.8%, IBS 9.3-10.4%. For trend the two errors cancel (measured 0.7-1.35 round trips per sleeve per
year vs the assumed 1.5, but XEON legs left out), so it lands at 0.35-1.11%, with the claimed 0.47-0.66 inside.
"Need XEON" holds only for slow strategies: it is roughly neutral for TOM and loses money for IBS.
Sources: the Xetra pass-through fees come from IBKR LLC's (.com) IBIS fee page; they are exchange fees, so probably the same
at IBIE. The overnight rate of 2.45% is inferred from IBKR's EUR BM (1.976 + 0.5); the results also hold at 1.90%.
Repo check: git -C "<repo>" status --porcelain -> empty (0 lines), run at the end of this verification.
