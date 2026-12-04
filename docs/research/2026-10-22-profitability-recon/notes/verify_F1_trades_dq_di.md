# verify_F1_trades_dq_di — adversarial data-integrity check of F1 "data-quality issues" claim (WIP)

Claim (F1_trades): data-quality issues affecting $ figures but not the verdict:
(1) registry static FX stale 8-14% (EUR 1.17 vs 1.08, GBP 1.35 vs 1.27, AUD 0.717 vs 0.65, CHF 1.28 vs 1.12); 91 trades booked NOK/SEK/EUR as USD;
(2) MTN labelled MTN Group (ZA/.JO) but $121-135 + NYSE hours = Vail Resorts; BMA = NYSE ADR;
(3) ib_execution commission fields in local units for NOK/SEK/AUD/GBp -> "$954 IB vs $574 booked" is a unit artifact, withdrawn;
(4) snapshots.vix NULL on all 130,500 rows -> VIX from ^VIX 1d; range 16.8-19.5 ~ no contrast;
(5) 19 open positions = 7 symbols, single EU scan 05-26 08:34 UTC; +110 unrealized vs 143 entry commissions; ~85-90% of equity in each of CON/HYB/SMT.

Work dir: C:/Users/user/AppData/Local/Temp/claude/C--Users-user-OneDrive-Dokumente-13-Claude-ai-Personal-Tradebot/20ca5cfc-99be-4486-b6ab-7a3076fe9f95/scratchpad/recon/work/verify/F1_trades/dq_di
(copies of f1_common.py [ONLY change: W re-pointed to dq_di], slices.py, decomp.py, peek4.py, ib_verify.py, open_positions.py; F1 logs in ./orig/)
Python: "C:/Users/user/anaconda3/envs/tradebot/python.exe" -B <script>, run from dq_di/. DB opened ?mode=ro only.

## Status log
- Step 0: copied scripts (md5 identical to F1), W re-pointed. Running exact re-run next.
- Step 1 (DONE): exact re-run in dq_di: slices.py (15 s) -> decomp.py (8 s) -> peek4.py -> ib_verify.py -> open_positions.py; stderr empty.
  `cmp` vs F1 originals: slices.log, decomp.log, ib_verify.log, open_positions.log BYTE-IDENTICAL. peek4.log reproduces the cited MTN/BMA rows and VIX counts.
  snapshots: 24,932 rows x 5 paper portfolios + 5,840 IB_LIVE = 130,500; count(vix)=0 in every portfolio.
  MTN/BMA registry rows: quote_ccy USD, fx_registry 1.0 (so the mislabel does NOT touch $ figures; only venue/hours/timeframe labels).
  OHLCV _meta/ticker_meta.parquet: Yahoo 'MTN' = EQUITY, exchange NYQ (NYSE), USD, history from 1997-02-04 (Vail Resorts NYSE IPO Feb-1997);
  'BMA' = NYQ, USD, from 2006-03-27 (Banco Macro NYSE ADR listing). No spot FX (=X) tickers in the cache; FX futures 6E/6B/6A/6S/6J present.
- Step 2 (DONE) FX labels, v1_fx_labels.py -> v1_fx_labels.log (10 s). Row-by-row: booked price / local 1h-bar close (OHLCV cache) at entry and exit.
  * Registry labels are consistent with the data across the WHOLE window incl. entries before 04-28 (no signals there): exit implied FX medians
    EUR-static 1.0800 (99.5% of exits inside the local bar at fx 1.08, 2.7% at 1.0), AUD 0.6484, CHF 1.1187, GBp 0.0127, JPY 0.0067;
    native rows EUR 1.0000 / NOK 1.0017 / SEK 0.9971. Stable pre/post 04-28. 0 static rows fit fx=1.0 instead of the registry.
  * 91 native-as-USD rows CONFIRMED: EUR 61 (NESTE.HE 27, NOKIA.HE 15, EDP.LS 10, EUROB.AT 9), NOK 27 (AUTO.OL 21, VAR.OL 6), SEK 3 (ABB.ST).
    7 native rows do not fit fx=1.0 exactly: 3 have no 1h bar at the exit ts, 4 are the NOKIA.HE 'TARGET' exits at 10.678 (implied 0.93-0.95 -> a bad exit price, not another FX).
  * Git (read-only): data/symbol_registry.json + src/core/symbol_registry.py have no commits after 2026-04-29 -> HEAD registry = registry in force 04-29..05-27.
    (git show/-S fail with 'mmap failed' = OneDrive dehydration; pre-04-29 diffs not readable, but the data test above covers that period.)
  * Staleness (CME futures / registry, static rows, median k): EUR +8.4%, AUD +11.2%, CHF +14.3%, GBP +6.3%, JPY -6.0%.
    => "stale by 8-14%" is inexact: GBP (the claim's own 1.35 vs 1.27) is 6.3%, and JPY (23 trades) is stale the OTHER way (registry 6% too high).
  * True-FX source: no spot FX or usable ADR pairs in the cache (only ASML/ASML.AS; sibling money_di got EUR 1.1722 vs 6E 1.1734).
    Futures-spot basis for a <=0.17y front month is <~0.6% (rate differentials), immaterial vs 6-14%.
- Step 3 (DONE) commissions, v2_comm_units.py -> v2_comm_units.log.
  * Code: src/ib_live/ib_executor.py:331/376/757/825 `commission = commission_local * fx` with fx = static registry get_fx_rate(symbol)
    (file unchanged since 2026-04-20 per git log). Booked fees take the IB fields from PR #55 (197db1b, 2026-04-30 19:33 UTC) on.
  * Data: field / registry FX gives round IBKR per-order minimums in TRADE currency: AUD 6.00 (10/10 legs), CHF 5.00, EUR 3.00 (70/72),
    GBP 3.00 (9/12; 8.60/9.12/9.38 = UK buys incl. stamp duty), NOK 49, SEK 49, USD ~1.00.
    => fields are NOT "local units" for AUD (AUD x 0.65) nor GBp (GBP x 0.0127 pence rate = ~100x too SMALL). Only NOK/SEK look local, because their registry FX is 1.0.
  * F1 gap 954.20 - 574.24 = 379.96 = NOK +285.99 (75%) + EUR +75.54 + AUD +21.19 - GBp 2.56 - USD 0.20.
  * Unit-corrected (true USD): IB 617.73 vs booked 469.04 (x k) / 468.81 (as-is) -> +148.7 (+32%) remains;
    all of it in the 60 rows closed BEFORE PR #55 whose 'booked' fee is the old paper estimate (IB 298.4 vs booked 149.8: EUR +84, NOK +29, AUD +23, GBp +13).
    Versus the ledger as recorded (574.24): IB true 617.73 -> +43.5 (+7.6%).
  * P2 labels all 136 rows fee_basis=ib_real_both, but 60 of them booked the paper estimate (closed <= 04-30 17:08 UTC) -> fee_basis mislabel.
  * Ledger side-effect not in the claim: on the 76 rows whose booked fee == IB fields, true USD differs by -105 (NOK -88, SEK -88 overstated; GBp +57 understated 100x; EUR +11).
    F1's x k FX correction does not fix the GBp 100x (k-scaling keeps it). Immaterial vs 4,229.
- Step 4 (DONE) open positions / MTN / VIX, v3_open_mtn_vix.py -> v3_open_mtn_vix.log; v4 inline SQL -> v4_vix_decisions.log.
  * Open positions: 19 rows, 7 symbols, entry_time 2026-05-26 08:34:16-08:34:32 UTC (one scan) CONFIRMED; entries inside their 1h bars;
    marks (updated 05-27 12:04) equal the 11:00 UTC 1h close within 0.3% -> fresh. Unrealized booked +109.77 (true FX +115.4) vs entry comm 142.63 (true 147.6) CONFIRMED.
    Share of equity: last snapshot equity = cash + marked positions exactly (CON 34.46 + 8,565.91 = 8,600.36). Invested share (booked):
    CON 98.8% (entry notional) / 99.6% (mark), HYB 89.8 / 90.1%, SMT 90.3 / 90.5%. => "about 85-90% in each" is WRONG for CON (~99%, $34 cash);
    HYB/SMT ~90% = top of range. (Notional/$10K = 85/68/79% does not give 85-90% either.) EXS1.DE/SAN.MC have no ledger row; filled EUR@1.08 (entry/1.08 inside the 1h bar).
    Side: snapshots.unrealized_pnl is inconsistent with positions (HYB -1,870 vs +21; CARVER +722 and MAX -698 with 0 open) -> not usable.
  * MTN: 38/40 trade legs inside the cached Yahoo-MTN 1h bar (NYQ, USD, history from 1997-02 = Vail Resorts IPO); 39/40 legs in NYSE hours, 31/40 outside JSE hours.
    Root cause in git (read-only): ab44ebf 2026-03-25 "rename ADR symbols to NYSE tickers (GGAL.BA->GGAL, BMA.BA->BMA, MTN.JO->MTN)": MTN Group's ADR is not 'MTN'.
    BMA: 8/8 legs inside Yahoo-BMA NYSE bars (correct ADR; only the .BA/AR/Buenos Aires labels are stale). Both quote_ccy USD @ fx 1.0 => NO $ effect, labels only.
    Side (not in claim): registry exchange_tz = 'Europe/Paris' for all continental EU stocks; wrong by +-1h for .HE/.AT/.LS (61 trades = the 61 EUR-native rows) -> F1 hour slices off by 1h for those.
  * VIX: snapshots 130,500 rows, typeof(vix)=null on all, 0 zeros -> CONFIRMED. F1 vix_prior over 892 trades min 16.76 max 19.50 (claim 16.8-19.5 OK);
    ^VIX window closes 16.29-19.50, intraday high 21.56 (04-23). Bot's own live VIX parsed from 4,738 MAX SKIP reasons ('VIX=..', 05-01..05-22): 16.5-20.0, median 17.8
    -> independent confirmation that the regime had ~no contrast (terciles cut at 17.83/18.43).

## VERDICT: WEAKENED (all five issues are real and none moves the edge verdict; several specifics are wrong or overstated)
1. FX: CONFIRMED in substance (EUR 1.17/1.08, AUD 0.717/0.65, CHF 1.28/1.12; 91 native rows = EUR 61 / NOK 27 / SEK 3, validated row-by-row vs market bars incl. pre-04-28).
   INEXACT: "8-14%" -> actual +6.3% (GBP, the claim's own pair) to +14.3% (CHF), and JPY is -6.0% (registry too high; 23 trades) — omitted.
2. MTN = Vail Resorts (NYSE) CONFIRMED (prices 38/40 legs in Yahoo-MTN bars, NYSE hours; origin commit ab44ebf). BMA = NYSE ADR CONFIRMED.
   FRAMING: both are USD @ fx 1.0 -> they do NOT affect any dollar figure (labels/venue/clock/timeframe only), despite the claim's header.
3. Commissions: headline withdrawal is right for the magnitude, but the MECHANISM is wrong and "unit artifact" is overstated.
   Fields = IB commission (trade ccy) x static registry FX (code ib_executor.py:331/376/757/825; data: AUD 6.00, EUR 3.00, GBP 3.00, CHF 5.00, NOK/SEK 49 per order).
   AUD is NOT local (AUD x 0.65); GBp fields are GBP x 0.0127 = ~100x too SMALL (not pence). Of the $380 gap, NOK = $286 (75%).
   Unit-corrected (true USD): IB $617.7 vs booked $469.0 -> +$148.7 (+32%) REMAINS, all in 60 rows closed before PR #55 (2026-04-30 19:33 UTC) that booked the old paper estimate.
   (vs ledger as recorded $574.2: +$43.5, +7.6%.) Supports F1's separate weaker statement "real non-US commissions >= booked"; P2 fee_basis 'ib_real_both' mislabels those 60 rows.
4. VIX: CONFIRMED (130,500/130,500 NULL; F1 range 16.76-19.50; bot's own live VIX in decision reasons 16.5-20.0).
5. Open positions: 19 rows / 7 symbols / one scan 05-26 08:34 UTC / +109.77 vs 142.63 CONFIRMED (marks fresh).
   WRONG: "about 85-90% of equity in each": CON ~99% invested (cash $34), HYB ~90%, SMT ~90% (snapshot equity = cash + marks).
Not-the-verdict check: verdict metrics are FX-free % returns; the FX fee issues only make net % slightly WORSE (NOK/SEK fee % understated, GBp fee 100x low) -> verdict unaffected.
Repo: git status --porcelain EMPTY at end.

## Refinements after review (v5_hyb_cash_steps.log; sibling verify/F1_trades/v2_altspecs.log)
- HYB denominator: final cash = 10,000 + sum(cash_events) exactly for every portfolio, so F1's unexplained 7267.T step-downs (HYB -430 on 05-14 03:32, -127 on 05-21 00:31)
  sit in HYB cash (RECONCILE cash_events: 05-14 +1,279.08/-1,281.18; 05-21 +596.61/-1,042.68). Adding the ~557 back -> HYB invested ~84% (vs 90.1% on snapshot equity).
  => CON ~99% (robust, cash $34), SMT ~90%, HYB 84-90% depending on denominator.
- The residual commission gap lives in 60 of the 65 rows closed before PR #55; the other 5 (MES/M2K-FUT $0.62/side, HUBS $1.00) are USD rows where the paper estimate equals IB by coincidence.
- exchange_tz side finding: the sibling's S5 tz-fix re-clocks exactly the 61 .HE/.AT/.LS trades (44 hour-bucket changes) and BH survivors stay 0 (q_min 0.999) -> no change to F1's hour-slice result.
- Direction of corrections: several make the data problems slightly WORSE than F1 says (GBp fees booked ~100x low; +$149 / +32% real commission gap remains on old-paper-tier rows; CON fully invested;
  fee_basis mislabel on 60/136 rows). None touches gross % returns; the fee issues push real net % down -> verdict unaffected.
