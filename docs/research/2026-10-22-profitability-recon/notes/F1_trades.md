# F1_trades — live P&L decomposition

Scripts: C:/Users/user/AppData/Local/Temp/claude/C--Users-user-OneDrive-Dokumente-13-Claude-ai-Personal-Tradebot/20ca5cfc-99be-4486-b6ab-7a3076fe9f95/scratchpad/recon/work/F1_trades/
Python: "C:/Users/user/anaconda3/envs/tradebot/python.exe" -B <script>, run from that folder. Inputs are the exports and the OHLCV cache only.
The DB was opened read-only twice: for `positions` (19 rows) and for a COUNT on snapshots.vix. No network calls, no repo imports.
Reproduce (about 30 s in total): slices.py > slices.log ; decomp.py > decomp.log ; equity.py > equity.log ; ib_compare.py > ib_compare.log ; open_positions.py > open_positions.log
(slices.py must run first: it writes trades_f1.parquet. decomp.py writes trades_f1_fx.parquet, which ib_compare.py reads.)

## VERDICT

**No slice has a credible positive gross expectancy.**
- The test family was 49 pre-specified ex-ante slices with at least 15 clusters each.
- Benjamini-Hochberg (BH) at q = 0.10 leaves 0 survivors for gross > 0, for net > 0 and for index-excess > 0. The minimum BH q is 0.999.
- Even before any correction, no slice is nominally significant. The smallest one-sided p is 0.12 (CARVER).
- 20 of the 49 slices have a positive point estimate, which is what noise around zero would give.
- The only credible effect is negative: MAX underperforms its index (excess q_BH 0.011, q_BY 0.048).

**The pooled gross mean is −0.115% per trade (95% CI −0.38 to +0.14).**
- The interval is from a union-cluster bootstrap (410 clusters). With 30 day-clusters it widens to −0.49 to +0.24.
- Cost drag averages 0.50% per trade, so the upper CI bound on gross edge is below the mean cost.
- Net is −0.62% per trade (CI −0.89 to −0.35).
- Measured against the regional index over each trade's own holding window, the result is −0.25% per trade (CI −0.52 to +0.02). Markets rose during these holds: SPY gained 8.1% from 04-14 to 05-27.
- An edge large enough to pay the observed costs (≥ 0.5% per trade) is excluded:
  - for the pooled book;
  - for HYBRID, MAX and SMART (CI upper bounds +0.03, −0.22 and +0.30);
  - but not for CONSERVATIVE (+0.57) or CARVER (+0.70), where the samples are too small.

**The "best" candidates fail the robustness checks.**
- CARVER is +0.26% per trade (p = 0.12).
  - Its +$237 gross comes entirely from CME futures: three TARGET trades worth +$2,315. Without futures, CARVER's gross is −$489.
- CARVER|EU is +0.57% per trade on paper prices. On the same 42 trades re-priced at the actual IB fills it becomes −0.49% per trade.
- MET-FUT (+0.20%), short trades (+0.10%) and |score| 40–50 (+0.10%) all flip sign between the two halves of the sample.
- Dropping the top 3 clusters turns almost every positive slice negative.

## Orientation (peek*.py)
- Read both manifests (01 OHLCV: P1 DID run, cache present; 02 exports).
- trades.parquet: 892 full closes; ret_gross_pct / ret_net_pct are in PERCENT units (4.6 = 4.6%), FX-free.
- signal_quality is ~constant (EXCELLENT 872 / GOOD 20) -> quality slice has almost no contrast; use |signal_score| buckets.
- No CFD trades at all (0 rows with asset_class cfd) -> CFD slice empty.
- Snapshots: `vix` is NULL on all 130,500 rows (SQL count(vix)=0 per portfolio) -> VIX regime taken from OHLCV benchmark ^VIX 1d (prior-day close, no look-ahead).
- Registry identity bug: "MTN" is labelled emerging/ZA/.JO (MTN Group) but trades at $121-135 during NYSE hours = Vail Resorts (NYSE). BMA labelled .BA but $78 USD = NYSE ADR. => venue slice puts all 52 "emerging" trades in US-listed.
- IB execution only on CARVER (177 of 179 CARVER trades have ib_execution; 136 CLOSED with real fees both legs).
- 19 open positions at shutdown: one EU scan batch 2026-05-26 08:34 UTC (PHIA.AS, EXS1.DE, ENR.DE, DHL.DE, SAN.MC, IFX.DE x CON/HYB/SMT + SAND.ST HYB [SEK booked as USD]).
- OHLCV has FX futures 6E/6B/6J/6A/6S (EUR/GBP/JPY/AUD/CHF vs USD) but no NOK/SEK.

## Pre-specified design (written BEFORE computing any slice outcome; bucket edges from non-outcome distributions, peek5.py)
- Unit: DB full-close trade (892). Primary edge metric: equal-weighted `ret_gross_pct` (% of recorded notional, FX-free). Net hurdle: `ret_net_pct`.
  USD (`pnl_*`) used only for the decomposition (as booked, ties to -3,903.95 / 4,228.88 / -8,132.83) + FX sensitivity.
- Cluster unit for CIs/tests: union-find of `cluster_id` (symbol+dir+30min across portfolios) and `scan_batch_id` (same-scan chain):
  52/609 cluster_ids span >1 scan batch, so they are merged into connected components ("ucl"). Comparison: `cluster_id`. Pooled sensitivity: entry UTC date (30 groups).
- Tests: cluster-robust (CR1) t, df = G-1, one-sided H1: mean>0 (gross; then net). CIs: cluster bootstrap percentile, B=10,000, seed 20261022.
  Slices with < 15 clusters: reported, NOT tested. MDE(80% power, one-sided 5%) = 2.486 x SE_cluster.
- Ex-ante BH family (q=0.10 and 0.05; BY as conservative check): portfolio(5); venue (US-listed incl. 52 "emerging" ADR/US rows; EU-continental; UK(.L); APAC(.AX/.T);
  CME futures; MET-FUT; CFD=0 trades); direction; entry hour exchange-local (stocks only) [<10,10,11,12-13,14-15,>=16]; weekday local Mon-Fri;
  |signal_score| [40-50,50-65,65-80,80-95,95-100]; prior-completed-session ^VIX close terciles (window range only ~16.6-19.5 -> little contrast);
  symbols with >=15 clusters; portfolio x venue cells with >=15 clusters.
- Ex-post DESCRIPTIVE only (outcome-conditioned, not in BH): exit_reason_norm (incl. FRIDAY_CLOSE/EOD_CLOSE by region), holding-time buckets
  [<1h,1-4h,4-24h,1-3d,>3d], top/bottom symbols by realized $, zero-gross scratches, fee by notional bucket.
- Credibility filters for any positive point estimate: split-half (entry date <= 2026-05-06 vs later), drop-top-3-clusters, index-excess return
  (1h bars: US ^GSPC, EU ^STOXX50E, UK ^FTSE, JP ^N225, AU ^AXJO, equity-index futures ES=F; commodities/MET no adjustment; beta=1), day-cluster CI.
- Data fixes: MTN/BMA -> US venue and New York clock; UK split from EU by market_hours; MET-FUT separate; quality slice dropped (872/892 EXCELLENT).

## Results 1 — slice table (slices.py -> slices.log, slices_all.csv; ~15 s)
Command: cd work/F1_trades && "C:/Users/user/anaconda3/envs/tradebot/python.exe" -B slices.py > slices.log
- Union clusters (cluster_id U scan_batch) = 410 components; cluster_id 609; entry days 30.
- OVERALL (892): mean gross -0.115%/trade, 95% CI [-0.379, +0.137] (union-cluster bootstrap); cluster_id CI [-0.339, +0.111]; day-cluster CI [-0.494, +0.236].
  => gross is NOT distinguishable from 0 (p(mean>0)=0.81). Net -0.616%/trade, CI [., -0.349]; mean fee drag 0.50%/trade (median 24 bps).
  Upper 95% bound of gross (+0.137%) < mean fee drag (0.50%) -> no plausible gross edge covers costs at this turnover/cost level.
  Win rate gross 49.7% (net 29.9%), avg win +1.62% vs avg loss -1.87%, payoff 0.87; PF gross $ 0.71, net $ 0.50. MDE (80% power) = 0.33%/trade.
  Index-excess (beta=1, same holding window, 1h bars): -0.248%/trade CI [-0.524, +0.022]; markets drifted up (signed index return +0.14%/trade).
- BH over m=49 testable ex-ante slices: 0 survivors for gross>0, net>0, excess>0 (all q_BH = 0.999-1.0). Only MAX is credibly NEGATIVE
  (gross q_BH=0.051; excess q_BH=0.011, q_BY=0.048).
- Positive point estimates (none credible): CARVER +0.26% [-0.17,+0.70] p=0.12; CARVER|EU +0.57% [-0.43,+1.64]; CARVER|US +0.32%; MET_FUT +0.20%;
  Friday entries +0.17%; |score| 40-50 +0.10%, 50-65 +0.09%. Split halves flip sign for MET, short, CARVER|US, score 40-50; drop-top-3-clusters turns
  most negative. CARVER's +$237 gross is entirely CME futures (+$725, three trades MES +770/+760, ZC +785); CARVER ex-futures gross = -$489.
- Ex-post: forced calendar exits FRIDAY+EOD 255 trades (28.6%): gross -2,730, fees 1,710, net -4,439 (55% of net loss).
  EOD_CLOSE 82: gross -2,932, win rate 7% (EU 45 trades: 0 winners, mean -3.13%) -> EOD rule dumps losers (outcome-selected).
  FRIDAY_CLOSE 173: gross +202, fees 1,148, net -946 (EU +755 gross). STOP_LOSS 147: -7,416 gross. TARGET 99: +3,277. TRAILING 345: +2,356 gross, fees 1,468.
  Holding 4-24h: 301 trades -3,381 gross (overnight losers).
- $ by venue (as booked): EU gross -1,857 / fees 2,458 / net -4,315; US -927/907/-1,834; APAC -815/295/-1,109; UK -357/444/-801; CME_FUT +64/66/-2; MET -13/59/-72.

## Results 2 — decomposition (decomp.py -> decomp.log)
- FX: true rates in window (CME FX futures 1d): EURUSD ~1.17 (registry 1.08), GBP 1.35 (1.27), AUD 0.717 (0.65), CHF 1.28 (1.12), JPY 0.0063 (0.0067).
  NOK/SEK assumed via EUR crosses 11.6/11.0 -> k~0.10. FX-corrected totals: gross -3,426, fees 4,097, net -7,522 (as booked -3,904 / 4,229 / -8,133).
- Fees concentrate in EU+UK: 2,902 of 4,229 (69%) on 337 trades (38%). Median fee bps: UK 118, EU 54, US 22, APAC 20, CME 0.9.
  EU/UK entries >= 04-29 (EU tier 8b49cc7): paper-estimate median 127 bps (n=148, $2,072) vs before 04-29 21 bps (n=129, $416). Real IB both legs after 04-29: median 40 bps (n=28).
- Gross loss by venue: EU -1,857 (48%), US -927 (24%), APAC -815 (21%), UK -357 (9%), CME +64, MET -13.
  By exit: STOP_LOSS -7,416, EOD_CLOSE -2,932 (EU -2,518), TARGET +3,277, TRAILING +2,356, FRIDAY +202.
- Near-scratch |gross|<0.25%: 161 trades (18%), gross -24, fees 581 -> net -605 (14% of fees bought nothing). Exactly flat: 9.
- $ concentration: top-5 |gross| trades (all CME futures) = +1,220; gross ex top-5 = -5,124; ex top-10 = -3,786. Futures swing $ by +-1.3K on ~10 trades.
  Shorts' $ loss (-1,381) = CME futures shorts (8 trades -1,301); MET shorts +60. CARVER +$237 gross = CME +725 (3 TARGET trades +2,315).
- Symbols: 164 traded, 68 gross>0, 41 net>0. Worst net: MYM-FUT -1,401 (4 tr), AUTO.OL -876 booked (= -88 FX-corrected, NOK), M2K-FUT -701, WKL.AS -677, EDP.LS -442.
- Partial-leg sensitivity (153 legs, +1,664 gross merged at position level): overall mean -0.112% [-0.363, +0.128]; CARVER +0.195 [-0.19, +0.59];
  $ gross incl partials -2,240 (commissions on legs not included). Verdict unchanged.

## Results 3 — equity curves (equity.py -> equity.log, equity_summary.csv)

**The 7267.T "artifacts" are not transient one-snapshot dips.**
- They are permanent equity step-downs at the entry bin, and they never reverse when 7267.T exits (peek6.py, peek7.py).
  - CARVER, 05-21 00:30: −703.
  - HYBRID, 05-14 03:30: −430.
  - HYBRID, 05-21 00:30: −127.
- No trade row explains them, and they account for most of the manifest's residuals (CARVER −531, HYBRID −639).
- The step-adjusted variant adds them back.

**Max drawdown by portfolio:**

| Portfolio | Snapshot 5-min, 04-28→05-27 (incl. unrealized) | Step-adjusted | Trades-only curve, 04-15→05-27 (full closes, net) |
|---|---|---|---|
| CON | −17.2% | −17.2% | −17.8% |
| HYB | −21.4% | −15.6% | −23.7% |
| SMT | −12.1% | −12.1% | −21.3% |
| CVR | −20.4% | −14.5% | −12.2% |
| MAX | −13.8% | −13.8% | −17.2% |

- **Every portfolio breaches the 10% drawdown limit in the success definition, within six weeks.**
- The combined 5×$10K book (trades-only) ends at −16.3% with a max drawdown of −17.9%.
- The decision log has no "max drawdown" halt category, only "Emergency halt" with 66–435 SKIPs. Whether the −10% realized-DD breaker ever fired is unverified here.

**Daily P&L (snapshot, 28 UTC days):**
- Mean −34 to −69 $/day; SD 100–232; median −31 to 0.
- Only 18–25% of days are up, and daily skew is negative (−0.5 to −1.7).
- Naive annualized Sharpe is −3.8 to −8.7. That is descriptive only: 28 days.
- Trades-only daily: the share of positive days is 9–28%. Worst days are −347 to −556; best days are +50 to +970 (CARVER).

**Benchmarks over 04-14→05-27:**

| Benchmark | Return | Max drawdown | Sharpe |
|---|---|---|---|
| SPY | +8.06% | −1.9% | 6.5 |
| ^STOXX50E | +1.44% | −4.9% | — |
| ^GDAXI | +4.71% | — | — |
| ^FTSE | −0.98% | — | — |
| ^N225 | +12.3% | — | — |

The bot lost 10–24% in a rising market.

**IB_LIVE vs CARVER paper:**
- IB_LIVE NLV: 12,654.90 → 12,238.33 (−417) from 05-15 to 05-27.
- CARVER paper over the same window: −1,265 raw, or about −566 after removing the −699 step. The two NLVs are not comparable as levels.

## Results 4 — paper vs IB, CARVER only (ib_compare.py -> ib_compare.log)

**Coverage:** 177 of 179 CARVER trades carry ib_execution.

| IB status | Trades | Paper net |
|---|---|---|
| CLOSED (both legs) | 136 | −418 |
| FAILED (paper only) | 15 | −223 |
| OPEN/PENDING_EXIT (IB exit never confirmed) | 26 | +161 |

**The 136 CLOSED trades:**
- Paper rows use the paper prices (entry_price equals ib_entry_paper_price on 100% of rows).
- IB fill shares differ from paper shares on 48 of 136 rows (35%), so the USD comparison is confounded. The USD gross bridge is: paper +156, share-count effect +857, entry slippage +525, exit slippage −1,131, giving IB +408.
- The per-trade return comparison is the clean one. IB gross return minus paper gross return:
  - mean −0.337 percentage points per trade (CI −0.535 to −0.153);
  - median −0.094 points.
- Round-trip adverse slippage, in bps:

  | Scope | Mean | Median | p90 |
  |---|---|---|---|
  | All | 32 | 9.5 | 106 |
  | EU | 98 | 28 | — |
  | US | 5 | 9 | — |

- On the 42 EU trades: paper +0.54% per trade, IB −0.49% per trade.

**Commissions:**
- The ib_execution commission fields sum to $954, against $574 of fees booked on the same 136 rows.
- EU real IB commission averages $17.50 per round trip, on a median notional of $924 (about 190 bps). Booked fees were $8.90 per trade.
- UK IB commission is $0.11 per trade, which looks like a pence/pounds unit quirk.
- **Conclusion: paper results are optimistic relative to IB execution in both slippage and commissions.**

## Results 5 — the 19 open positions (open_positions.py -> open_positions.log)

- They come from a single EU scan at 2026-05-26 08:34 UTC.
  - 7 symbols: PHIA.AS, EXS1.DE, ENR.DE, DHL.DE, SAN.MC and IFX.DE in each of CON, HYB and SMT, plus SAND.ST in HYB (SEK booked as USD).
  - Effectively that is about 7 observations.
- Notional held: CON $8.5K, HYB $6.75K, SMT $7.9K. That is roughly 85–90% of equity in correlated EU large caps from one scan.
- Unrealized at 05-27 12:04 UTC was +109.77, against entry commissions of 142.63. Entry commission is about $8.2 per $1.4K position, roughly 0.6% per side.
- If every position hit its stop: CON −343, HYB −329, SMT −376.
- No inference drawn.

## Where the money went (as booked; FX-corrected in brackets)

**Gross −3,904 [−3,426]:**
- By exit reason: STOP_LOSS −7,416 and EOD_CLOSE −2,932 (EU −2,518; only 7% of EOD closes win), offset by TARGET +3,277, TRAILING_STOP +2,356, FRIDAY_CLOSE +202 and other exits +608.
- By venue:

  | Venue | Gross | Share |
  |---|---|---|
  | EU | −1,857 [−1,278] | 48% |
  | US | −927 | 24% |
  | APAC | −815 | 21% |
  | UK | −357 | 9% |
  | CME | +64 | — |
  | MET | −13 | — |

- By portfolio: HYB −1,483, SMT −1,145, MAX −871, CON −642, CARVER +237.
- In USD, about 10 CME futures trades dominate the swings: the top-5 trades by |gross| sum to +1,220. Stocks alone grossed about −3,956.

**Fees 4,229 [4,097]:**
- EU 2,458 (58%) and UK 444 (10%) make up 69% of fees on 38% of trades.
- Median fee by venue: EU 54 bps, UK 118 bps, US 22 bps, APAC 20 bps.
- On EU/UK entries from 04-29 onward (the EU tier), the paper-estimated fee has a median of 127 bps against 21 bps before.
- Near-scratch trades (|gross| < 0.25%) are 18% of trades and burned $581 of fees, 14% of the total, for −$24 gross.

**Forced calendar exits** are 255 trades: 28.6%, not the ~23% in the brief.
- Net −4,439, which is 55% of the net loss.
- EOD_CLOSE behaves as a loser-dump rule: 0 of 45 EU EOD exits were winners, with a mean of −3.1%.

## Caveats

- **Partial legs:** excluded from the headline. A position-level sensitivity (153 legs, +$1,664 gross, commissions not included) leaves the verdict unchanged: pooled −0.112% per trade (CI −0.36 to +0.13).
- **NOK/SEK FX** is assumed through EUR crosses (11.6 / 11.0). The other currencies use CME FX futures.
- **Small samples:** VIX at entry only ranged from 16.8 to 19.5, so the VIX slice has almost no contrast. signal_quality is EXCELLENT on 98% of trades, so that slice was dropped. CFD had 0 trades.
- **Statistical caveats:**
  - The slice tests are in-sample, on one six-week, rising-market regime.
  - The power per portfolio is limited: the minimum detectable effect is 0.42–0.60% per trade.
  - Day-clustered CIs are wider still.
- **Data bugs found:**
  - MTN is labelled MTN Group (ZA, .JO), but the prices and hours are Vail Resorts on the NYSE.
  - The registry's static FX rates were stale by 8–14%: EURUSD 1.17 vs 1.08, AUD 0.717 vs 0.65, CHF 1.28 vs 1.12, GBP 1.35 vs 1.27.
- **Repo state:** `git status --porcelain` on the repo was empty (checked at the end).

## Results 6 — IB-side verification (ib_verify.py -> ib_verify.log; stale_entry.py -> stale_entry.log)

**Commission gap: mostly a units problem.**
- The ib_execution commission fields are in local units for some currencies:
  - NOK and SEK show 98 per trade (4 NOK trades: IB fields 392 vs 106 booked);
  - AUD fields are larger than booked;
  - GBp fields look like pence.
- On USD rows they match the booked fees: 142.85 vs 143.20.
- On EUR rows without partial exits, the IB fields exceed booked fees by 55% (178 vs 115, n = 27). The unit is uncertain.
- **The "$954 vs $574" headline is therefore withdrawn.**
- Weaker statement kept: real EU commissions are at least as high as booked, and probably higher. Low confidence.

**Share mismatch rows: explained by partial exits.**
- 28 of the 48 mismatches have partial exits. The other 20 have IB shares ≈ 2× the paper shares, which is the manifest's "undetected partial" pattern. Median ratio of IB to paper shares: 1.99.
- The USD bridge is therefore not comparable. Only the paired % comparison is valid.
- The futures "slippage" of +1,031 / −971 is basis between the continuous `=F` series and the specific contract month. It nets to about +60.

**Paired per-trade comparison (IB return − paper return, in percentage points):**

| Group | n | Mean (95% CI) | Median (95% CI) |
|---|---|---|---|
| All | 136 | −0.337 (−0.54 to −0.15) | −0.094 (−0.18 to −0.05) |
| EU | 42 | −1.025 (−1.56 to −0.54) | −0.28 (−0.76 to −0.07) |
| EU excl. FX-bug rows | 26 | −0.80 (−1.50 to −0.17) | −0.19 (−0.60 to +0.03) |
| US | 57 | −0.05 (−0.20 to +0.10) | −0.09 (−0.19 to −0.01) |

**The largest EU gaps come from stale paper entry prices.**
- In those cases the paper entry price sits outside the market's 1h range at entry, and often equals the close from 4 hours or more earlier. The IB fill sits inside the range.
- Examples: NOKIA.HE paper 9.41 = close 4h earlier, market 9.55–10.05, IB 9.84. NESTE.HE 27.69 vs 28.41–28.98. SPM.MI 4.60 vs 4.72–4.80. IFX.DE 52.13 vs 55.07–55.40.
- This is consistent with P1's 4h cache TTL with a frozen forming bar.

**How common it is, across all stock trades** (paper entry price outside the 1h bar range containing the entry timestamp; corporate-action symbols excluded):

| Venue | Paper entries outside the 1h range |
|---|---|
| EU | 32.6% (all 4h) |
| UK | 16% |
| APAC | 15% |
| US | 0.8% |

- Exits are mostly inside the range (EU 95.8%).
- Across the whole ledger, the average direction of the EU entry bias against the bar midpoint is small (mean +11 bps, median 0). That metric is confounded by price momentum inside the bar.
- **Implication:** paper EU fills are unreliable trade by trade. Where real fills exist (CARVER), they are about 1 pp per trade worse.

**Realistic cost floor:** about 0.32% per trade (US median fee 22 bps + median IB round-trip slippage 9.5 bps).
- The pooled gross CI upper bounds (+0.14 union clusters, +0.24 day clusters) both sit below it.
- The verdict therefore does not depend on the fee-accounting bugs.

**Family size:** the MET-FUT symbol slice duplicates the MET_FUT venue slice, so the effective m is 48. No result changes.
