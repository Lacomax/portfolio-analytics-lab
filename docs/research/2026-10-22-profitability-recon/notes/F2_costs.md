# F2_costs — costs as they were, and for ONE EUR 10,000 EUR-base IBIE account

Agent: F2_costs. Started 2026-10-22 ~21:35 local. Status: COMPLETE (see TL;DR + Part E at the end).
Work dir: recon/work/F2_costs/ (all scripts + outputs). Python: tradebot env, -B/-I. DB read-only (?mode=ro).

## 0. Inputs read
- notes/02_exports_manifest.md, 01_ohlcv_manifest.md, 00_db_schema.txt
- Prior cost work by other agents (reuse facts, recompute myself): notes/V_R1_reddit_costs.md,
  verify_R1_reddit_coststack.md, verify_R1_reddit_fees.md, verify_R3_costs_di.md, verify_R3_fees73.md,
  verify_R3_granularity.md, verify_R3_maxdd_vol.md.
  Key prior facts: IB paper account charged FIXED-plan minimums (EUR 3/side, CHF 5, NOK/SEK 49, EDP.LS EUR 6);
  paper commission part ~14 bps above IB real commission on same EU tickets; UK IB commissions x0.0127 (pence bug);
  paper model books spread+slippage inside "fees".

## Log
- 21:40 Code facts: paper entry_price = live tick (signal["price"], Yahoo 1m via PriceFetcher) x static registry fx
  (entry_pipeline.py:98-119, 766, 794-806). signals.price = same live tick (state_manager.save_signals L1214) in LOCAL ccy;
  c_signal_price = forming-bar close (scanner.py:139). trades.signal_id NULL on 892/892 -> join on symbol+time.
  Paper "fees" = calculate_commission (src/core/commission.py:199-305) = base commission + spread_pct + slippage_pct
  + quadratic impact; US stocks: $0.005/sh min $1 max 1% + 1bp + 1bp; EU (from 04-29): $0.005/sh min $4 max 2% + 20bp + 10bp;
  futures: registry commission_per_side x contracts; CFD: spread_bps x value.

## Official fee sources fetched 2026-10-22 (Exa web_fetch; WebFetch HTTP 403)
- IBIE stocks (incl. Europe): https://www.interactivebrokers.ie/en/pricing/commissions-stocks.php
  US: Fixed USD 0.005/sh min 1.00 max 1% (reg fees on top); Tiered 0.0035/sh min 0.35 + exch + clearing 0.0002/sh +
  pass-through (NYSE comm*0.000175, FINRA comm*0.00056); SEC fee 0.0000206 x sale value; FINRA TAF 0 (fee holiday
  Oct 1-Dec 31 2026); CAT 0.000003/sh.
  Germany/France/NL/BE/IT/AT: Tiered 0.05% min EUR 1.25 max EUR 29 + exch/clearing; Fixed SMART 0.05% min EUR 3.00 (none
  on top; Euronext ETF EUR 0.75/exec pass-through note 3); Fixed direct 0.10% min EUR 4. Spain: Fixed only (EUR 3/4).
  UK GBP: Tiered 0.05% min GBP 1.00; Fixed GBP 3.00. CH: Tiered min CHF 1.50 max 49; Fixed CHF 5. Nordics min 10/49 local.
  "Directed API orders cannot use Tiered; SmartRouted API orders can use either". PTM levy GBP 1.50 conditional.
  (Full page copy saved by verifier: work/verify/R1_reddit/coststack/ibkr_ie_stocks_page.md; my fetch matched rows.)
- IBIE futures: https://www.interactivebrokers.ie/en/pricing/commissions-futures.php
  USD standard <=1000/mo: 0.85/contract; micros (MES MNQ M2K MYM 10Y MCL MGC SIL ... E-nano, spot-quoted): USD 0.25;
  E-micro FX + 1OZ: USD 0.15; EUR (Eurex) EUR 0.65 ... + exchange + regulatory fees.
- IBKR exchange-fee recovery pages (interactivebrokers.com, pass-through, non-member):
  CME https://www.interactivebrokers.com/en/accounts/fees/CME.php : MES/MNQ/M2K 0.35, M6E 0.24, reg 0.01
  COMEX https://www.interactivebrokers.com/en/accounts/fees/COMEX.php : MGC 0.70, 1OZ 0.50, reg 0.01
  NYMEX https://www.interactivebrokers.com/en/accounts/fees/NYMEX.php : MCL 0.60, reg 0.01
  CBOT https://www.interactivebrokers.com/en/accounts/fees/CBOT.php : MYM 0.35, micro yield 10Y 0.30, ZN 0.80, reg 0.01
  => all-in per side: MES/MNQ/M2K/MYM 0.61, MGC 0.96, MCL 0.86, M6E 0.40, 10Y 0.56, 1OZ 0.66, ZN 1.66 USD.
- FX: https://www.interactivebrokers.ie/en/pricing/commissions-spot-currencies.php : 0.20 bp, min USD 2.00/order;
  auto-conversion "typically add or subtract 0.03%".
- Market data (non-pro/month): https://www.interactivebrokers.ie/en/pricing/market-data-pricing.php (+ .com same table):
  Cboe EU Equities L1 waived; Deutsche Boerse ETFs waived; Eurex Core L1 waived; Spot Market Germany (Xetra) L1 EUR 16.25;
  LSE UK L1 GBP 1.00; SIX L1 CHF 6.50; Euronext Cash L1 EUR 91.50; Europe Equity&Derivative Display Value Bundle EUR 12.50
  "base waived for activity"; CME/CBOT/COMEX/NYMEX RT L1 USD 1.55 each; US Securities Snapshot & Futures Value Bundle
  USD 10 (waived at USD 30 commissions); US Futures Value Bundle PLUS USD 5; US non-consolidated streaming free.
- Transaction taxes on BUYS (statutory, official pages fetched 2026-10-22):
  UK SDRT 0.5% on electronic purchases of UK-incorporated shares: https://www.gov.uk/tax-buy-shares/buy-shares-electronically
    (UCITS ETFs not UK-incorporated shares -> not in scope; foreign shares bought outside UK normally exempt: https://www.gov.uk/tax-buy-shares)
  France TTF 0.4% since 2025-04-01 (art. 235 ter ZD CGI; French HQ, mcap > EUR 1bn):
    https://www.legifrance.gouv.fr/codes/id/LEGISCTA000025515885 , https://bofip.impots.gouv.fr/bofip/14605-PGP.html/ACTU-2025-00034
  Italy FTT doubled from 2026-01-01: 0.2% on regulated markets/MTF, 0.4% OTC (Italian issuers, mcap >= EUR 500m):
    https://www.agenziaentrate.gov.it/portale/schede/pagamenti/imposta-sulle-transazioni-finanziarie/infogen-imposta-transazioni-finanziarie
  Spain ITF (shares of Spanish cos mcap > EUR 1bn): https://sede.agenciatributaria.gob.es/Sede/en_gb/declaraciones-informativas-otros-impuestos-tasas/impuesto-sobre-transacciones-financieras.html
    rate 0.2% = statutory (Ley 5/2020); the page snippet did not show the rate -> not re-verified.
- Futures margins (indicative; NOT official IBKR page, which is dynamic): ProRealTime "Interactive Brokers margins" mirror
  https://www.prorealtime.com/en/interactive-brokers/margins (undated): MES init 1,929 / overnight 2,756; MNQ 3,247/4,638;
  M2K 826/1,179; MYM 1,111/1,587; MGC 2,714; MCL 1,625; M6E 544; 10Y micro yield 608; ZN 2,783 USD.
  Cross-check: CME MES exchange maintenance USD 2,608 long (goldencapitalpartners.com/futures-margin/mes, retrieved 2026-10-19).
  Margins are NOT the binding constraint at EUR 10K (notional/vol are) -> used only as context.

## Part A results (work/F2_costs/f2_a_as_were.py -> f2_a_as_were_output.txt; f2_a_checks.py -> f2_a_checks_output.txt)
Cmd: cd work/F2_costs && "C:/Users/user/anaconda3/envs/tradebot/python.exe" -B f2_a_as_were.py > f2_a_as_were_output.txt
- Recorded RT fees, bps of notional (median [cluster-boot 95% CI], mean): ALL 23.7 [22.5,25.5], mean 50.1 [44.9,56.4];
  EU ex-UK 54.1 [34.9,104.6] mean 89.9; UK 117.9 [20.9,124.0] mean 91.6 (no SDRT in paper); US-listed 22.5 [21.2,23.7];
  Asia 20.3; futures per contract/side 0.62 (MET 0.25, ZC 1.50). Fee/trade mean USD 4.74 [4.26,5.27].
  EU stocks (EUR + FX-bug) = 57% of all fees (1,495 + 908 of 4,229). FX-bug NOK rows: NOK 49 min on NOK ~1,440 orders.
- Turnover: 4.25 trades/day/portfolio (3.35 CON .. 5.57 HYB per cal-day; 4.6-7.5 per weekday); notional turnover
  33-96x capital per month; fees 5.4-7.8% of capital per month per portfolio (all: 6.14%/month); gross was -12.95..+1.72%/month.
- Accumulator snapshots.fees_total 5,389.10 vs ledger 4,228.88 (residual only in partial-taking portfolios; CON 49.93 = open
  entry fees) => ledger is a LOWER bound. IB_LIVE snapshots: total_commissions = fees_total = 0 on 5,840/5,840 rows (unusable).
- IB paper account simulated FIXED pricing: EUR 3.00 (55/55 EUR legs), EUR 6 (.LS), CHF 5, NOK/SEK 49, AUD 6, GBP 3 (+SDRT on
  UK buys), USD 0.005/sh min 1. Futures per ct/side: MES/M2K 0.62, MCL 0.77, MET 0.32, ZC 3.02 (registry 0.62/0.62/0.25/1.50).
- Estimator bias, per leg, like-for-like (same shares/price), commission part: US/EM exact (bias 0.0 bps, n=118);
  EU EUR +5.2 bps [4.9,8.1] (paper USD 4 min vs EUR 3); AU paper/IB 0.26 (AUD 6 min; AU falls to US schedule; -19 bps/leg);
  CH 0.71; UK paper omits SDRT (IB entry 56 bps vs exit 27 bps); futures ZC 2x under, MET -22%, MCL -20%.
  Total (paper full vs IB all-in = comm + adverse fill vs paper price): EU median paper +34 bps/leg [26,49] OVER, but MEAN
  paper 73 vs IB all-in 126.5 [69,199] (heavy-tailed fills, IFX.DE +597 bps -> stale Yahoo reference) => EU inconclusive;
  US paper -3.2 bps/leg [-5.0,-0.8] UNDER (1+1 bp spread/slip vs measured ~8 entry / 4 exit).
- Slippage: signals.price IS the paper entry tick (ratio to entry/fx = 1.0000 median, 91% within 1 bp) -> signal->paper
  slippage is zero by construction. Scan-to-entry drift (forming-bar close vs live tick): median 0, mean +7.5 bps [-2.0,16.8],
  |p90| 208 bps on 4h -> staleness noise, not a systematic cost. IB fill vs paper price (simulated fills): entry median
  4.8 bps [0,10.8], exit 4.0 [2.2,5.3]; US entry 8.1 [0,15.3]; EU entry 10.5 (mean 57.6, tail to 597).
- IB-real-both round trips (n=136): RT all-in median EU 125 bps [86,277], US 41 [21,50], UK 96, futures 10.

## Part B results (f2_b_breakeven.py -> f2_b_breakeven_output.txt)
Cmd: cd work/F2_costs && "C:/Users/user/anaconda3/envs/tradebot/python.exe" -B f2_b_breakeven.py > f2_b_breakeven_output.txt
Standardized ticket EUR 2,000 (=20% max position) for stocks, futures at own contract notional; EUR base; Tiered/Fixed;
taxes on buys (UK SDRT; FR/IT/ES FTT only if held overnight); auto-FX 0.03%/side for non-EUR; JP (23) not repriced.
- Break-even gross move = RT cost. IBIE Tiered RT (median): US 0.10%, EU EUR 0.14%, UK 0.20% (median dominated by SDRT-exempt
  EQQQ/GLEN; UK-incorporated buys ~0.7%), CH 0.25%, AU 0.35%, MET 0.27%, CME futures 0.01%. Fixed: EU 0.30%, US 0.15%.
  Recorded paper RT: EU EUR 0.47%, FX-bug 0.74%, UK 1.18%, US 0.23%.
- Realized: median |gross| 0.5-2.5% by market, median MFE 0.5-1.3%; 23-46% of stock trades never had MFE above the IBIE
  all-in RT cost (EU 24%, US 24%, US ADR 46%, AU 33%); <1h holds: 48%.
- Break-even win rate p* = (L+c)/(W+L): ALL 0.63 (IBIE tiered+slip) / 0.68 (recorded) vs realized gross win rate 0.50.
- Gross edge per trade (mean ret_gross_pct, cluster CI, excl JP, n=869/595 clusters): -0.127% [-0.348, +0.097] = no edge.
  Replayed net under IBIE: Tiered -0.335% [-0.558,-0.109]; Tiered + measured slippage -0.444% [-0.666,-0.217]; Fixed
  -0.420% [-0.645,-0.195]; recorded -0.633% [-0.858,-0.405]. => Real-deployment costs (~0.21-0.32% RT vs recorded 0.51%)
  would have cut the loss by ~30-47% but NOT made any market positive. Only futures had a positive gross point estimate
  (+0.115% [-0.255,+0.526], n=81) and it is ~0 net.

## Part C results (f2_c_ibie_model.py -> f2_c_ibie_model_output.txt)
- RT cost vs order size (EUR base): Xetra UCITS ETF Tiered 0.26% @1k, 0.135% @2k, 0.11% @>=2.5k (+3bp half-spread -> 0.17%);
  Fixed 0.60% @1k, 0.30% @2k, 0.10% @>=6k. EU stock Tiered ~0.12% @>=2.5k; FR +0.4% TTF; UK +0.5% SDRT -> ~0.67-0.70%;
  US $100 stock Tiered USD-held 0.04% @2k (auto-FX adds 0.06% RT -> 0.10%).
- Viable size/count (RT commission <= 0.15%): Xetra ETF Tiered >= EUR 1,800 (<=5 positions), Fixed >= EUR 4,000 (<=2);
  EU stock Tiered >= 1,900 (<=5); US Tiered USD-held >= 450. Tiered never < 0.10% RT on EUR venues (0.05%/side rate).
  Tiered needs SmartRouted API orders.
- Fixed annual lines: market data 0 (Xetra ETFs L1 + Cboe EU waived) to EUR 195/yr (Xetra L1, 1.95%); CME..NYMEX L1 4x
  USD 1.55/mo = EUR 64/yr (0.64%); US NBBO bundle EUR 149/yr (waivable at USD 30 commissions/mo). 0% interest on first
  EUR 10K.
- Cost budget = 25% of 2.7-4.5%/yr edge = 0.68-1.12%/yr. Families (% of EUR 10K/yr): ETF rotation 2x5,000 at 0.5/1/2
  switches/mo 0.51/1.01/2.02% (Tiered), +EUR 300 trims 1.34% (Tiered) / 1.82% (Fixed); ETF long/flat trend 4 sleeves
  0.13-0.43%; weekly micro-futures trend 4 x 1 ct 0.62-0.87% (+data 1.10-1.34%); daily MR single stocks 6.6-56%/yr.
- Max RT/yr within budget (whole account): ETF EUR 5,000 tickets 8-13; EU stock EUR 2,000 Tiered 15-25 (Fixed 9-15);
  US EUR 2,000 Tiered 49-82 (auto-FX 26-44); MES 32-53 contract RTs. Bot ran ~1,551 RT/yr per portfolio = 20-100x over.
  Per-trade form: gross edge per RT >= 4 x RT cost (EU stock Tiered EUR 2,000: >= 0.89%).

## Part D results (f2_d_micro_futures.py -> f2_d_micro_futures_output.txt)
- Prices 2026-10-21, EURUSD 1.1236 (6E=F). Notional per contract (EUR): MES 34.7K (3.5x account), MNQ 53.4K (5.3x),
  M2K 12.4K, MYM 23.6K, MGC 36.9K, MCL 8.6K, M6E 12.5K, ZN 93.6K, 1OZ 3.7K. Daily USD vol per contract (1y / 5y):
  MES 311/418, MNQ 746/875, M2K 159/197, MYM 213/250, MGC 747/500, MCL 343/256, M6E 47/69, micro 10Y 43/65 (ZN-derived,
  Dmod 6.2; 39-46 for Dmod 5.7-6.7), ZN 277/425, 1OZ 75/50.
- As % of EUR 10K annual vol, one contract: MES 44%, MNQ 105%, M2K 22%, MYM 30%, MGC 106%, MCL 48%, ZN 39%, M6E 6.6%,
  micro 10Y 6.0%, 1OZ 10.6%. DD<10% => ~6% vol budget = EUR 37.8/day: ZERO contracts of any listed micro fit (M6E/10Y alone
  are ~1.0-1.1x the whole budget). At 10%: 1 x M6E or 1 x 10Y. At 20%: 3 x M6E/10Y, 1 x 1OZ; still 0 MES.
- Diversified (N=4 or 6, rho 0-0.2, IDM 1.6-2.4): per-instrument fractional contracts 0.02-0.5 at 6% -> all round to 0.
- Min capital for 4 contracts at 6% vol: MES EUR 293K, M2K 149K, MGC 704K, M6E 44K, 10Y 40K. Margin (indicative, undated):
  MES ~USD 2.8K overnight = 25% of account. Roll-jump check: <=1 day >5 sd in 1y per series (MGC/1OZ: 2026-01-30 gold
  crash, MCL); CL=F has negative 2020 prices (log warning) outside the 5y window.

## TL;DR (F2_costs)
1. As run: 4.25 trades/day/portfolio, fees 6.1% of capital per MONTH (5.4-7.8% by portfolio) on the ledger, a lower bound
   (accumulator 5,389 vs ledger 4,229). Median RT fee 24 bps (mean 50); EU ex-UK 54 bps median / 90 mean = 57% of all fees.
2. Paper estimator vs IBKR-paper commissions: commission part exact for US (Fixed USD 0.005/sh, min 1); EU +5 bps/leg
   (USD 4 vs EUR 3 min); AU understated ~3.8x (falls through to the US schedule; IB charged AUD 6); UK ignores SDRT; ZC 2x low.
   Total (with modelled spread/slippage): US understated ~3 bps/leg; EU over on the median (+34 bps/leg) but under on the
   mean (73 vs 127 bps) because simulated IB fills vs the Yahoo reference price have a fat tail -> inconclusive for EU.
3. Slippage: signal->paper is zero by construction (signals.price is the paper entry tick); scan-to-entry drift is noise
   (mean +7.5 bps, CI spans 0; |p90| ~2% on 4h); IB-paper fills ~5 bps adverse per side (median), EU tail to 600 bps.
4. Break-even: the 892 trades have NO gross edge (mean -0.13%/trade, CI -0.35..+0.10). Re-priced on the real IBIE EUR
   schedule (0.21-0.32% RT avg) they still lose -0.34..-0.44%/trade (CI excludes 0). Required win rate 0.63 vs 0.50 realized.
5. Real deployment (EUR 10K, IBIE EUR base): Tiered (SmartRouted API only) ~0.11-0.12% RT on EUR venues for tickets >=
   EUR 2,500 (Fixed needs >= 6,000 for 0.10%); <= 4-5 positions at sensible cost; UK +0.5% SDRT, FR +0.4% TTF, IT +0.2% on buys.
   Cost budget 0.68-1.12%/yr fits: ETF trend (0.13-0.43%/yr), ETF rotation <= ~1 switch/month (0.5-1.0%), weekly micro-fut
   trend commission-wise (0.6-0.9%, +0.5% data). Daily single-stock mean reversion costs 6.6-56%/yr -> not viable.
   Max turnover within budget: ~8-25 RT/yr on EUR stock/ETF tickets, ~50-80 on US stocks held in USD; bot ran ~1,550.
6. Micro futures at EUR 10K: one MES = EUR 34.7K notional, 44% of account annual vol; MNQ/MGC ~105%. Under the ~6% vol
   budget implied by DD<10%, zero contracts of any listed micro fit (M6E and micro 10Y each ~= the whole budget).

## Caveats
- IB account was IBKR PAPER (port 7497): commissions follow the Fixed schedule but fills are simulated; "IB slippage" is vs the
  bot's Yahoo reference tick (possibly delayed for EU venues), so it mixes data latency with execution.
- Tiered third-party fees and all half-spreads are ASSUMPTIONS (marked in scripts); Finland/Greece rows assumed = EUR venue row;
  Spain ITF 0.2% statutory, not shown on the fetched page; GLEN.L assumed SDRT-exempt (Jersey); JP not repriced (no IBIE row).
- Futures margins: indicative third-party mirror (undated), context only. 10Y micro yield vol derived from ZN=F with Dmod 6.2.
- Edge anchor (2.7-4.5%/yr) is from verify_R3_maxdd_vol, not derived here.
- Ledger excludes partial legs (their fees are in the accumulator, not in trades).

## Part E sensitivities (f2_e_sensitivity.py -> f2_e_sensitivity_output.txt; f2_e_check.py)
- Position-level replay INCLUDING partial legs (153 linked; 141 unvalidated) + one extra IBIE order per partial:
  gross -0.122% [-0.331,+0.087]; net IBIE Tiered -0.338% [-0.547,-0.129]; + measured slippage -0.447% [-0.656,-0.237]
  (validated-only partials: -0.120 / -0.328 / -0.437). Partials are taken on winners whose final rows were also positive
  (+1.93% -> +1.95% per position), so they add USD (+1,664 gross) but barely move the per-trade % -> TL;DR #4 holds.
- True-USD fees: 4,228.88 bot-USD -> ~4,043 USD (EUR static rows x1.1714/1.08; FX-bug EUR x1.1714; NOK/SEK x0.095 ASSUMED).
- Smaller index futures on the IBIE micro/nano schedule (multipliers from secondary sources, PRIIPs-KID unverified):
  NES ($0.50xS&P) 4.4% of account vol -> 1 contract at 6%; QRTY ($1xR2K) 4.5% -> 1; QNDX ($0.10xNDX) 5.3% -> 1;
  QSPX 8.8% -> 0 (1 at 10%); NNQ 10.5% -> 0. So "zero fit" is scoped to the listed micros.
- 4 x 1-contract micro book (MES,MGC,M6E,10Y) fits on COST (0.6-0.9%/yr) but FAILS on RISK (~160% of account vol vs 6%).
  Only book that fits at 10-20% vol: 1 x M6E + 1 x micro 10Y (~8.9% vol at rho 0): 0.25-0.36%/yr + data -> 0.57-0.67%/yr.
- Small-n warnings: AU legs n=11/3 symbols, CH 3/2, JP 5/2 -> CIs not meaningful; AU: commission part paper/IB = 0.26
  (IB ~3.8x paper), full estimate IB/paper 2.79x. EU +5 bps commission bias partly static-FX artifact (EUR 3 = USD 3.24 at
  1.08 but ~3.51 at 1.17 -> ~+3 bps at live FX). pct_paper_fee in A1 undercounts paper rows (pre-PR55 rows with IB fields
  still carry paper fees; verify_R1_reddit_fees).
- Registry: 10Y-FUT carries ZN specs (ZN=F, mult 1000, comm 0.85), not the CME micro 10Y yield contract (DV01 USD 10).
