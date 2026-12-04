# Completeness critic: gaps in SYNTHESIS.md (2026-10-22)

This is the output of the recon workflow's final critic agent (run wf_aedfdfe3-80a). It is a single pass and was **not** independently verified, except where the errata at the top of [SYNTHESIS.md](SYNTHESIS.md) say Claude checked a point. The scripts it cites under `work/CRIT_completeness/` were not copied (see errata item 7).

| # | Priority | Could change headline | Gap |
|---|---|---|---|
| 1 | high | **yes** | D1–D4 directions rest on priors; no slow-strategy backtest was run |
| 2 | high | no | B5 drawdown breaker: five /resume overrides and a truncated drawdown |
| 3 | medium | no | Partial-exit legs understate the $ figures |
| 4 | medium | no | Pre-window live record (CON 03-06 → 04-14) was never read |
| 5 | medium | no | No German tax layer |
| 6 | medium | no | IBIE cost and availability facts are unresolved |
| 7 | low | no | Verdict labels for US and futures contradict the synthesis's own rule |
| 8 | low | no | Portfolio rule sets never replayed on the multi-year grids |
| 9 | low | no | Sub-hour holds are 13%, not 48% |
| 10 | low | no | Source of the 'MAX 0.301 / SMART 0.253 …' figures |
| 11 | low | no | IB paper account state is missing from Tier 1 |
| 12 | low | no | No verdict for crypto, forex or CFD vehicles |

## 1. D1–D4 directions rest on priors; no slow-strategy backtest was run

**Priority:** high. **Could change the headline:** yes.

The redesign directions D1–D4 (SYNTHESIS §6) and the scorecard's return and drawdown ceilings rest entirely on priors from literature and iid Monte Carlo. R3 ran before the OHLCV cache existed (R3 §7: 'no family was re-backtested'), and no agent ran a slow-strategy backtest afterwards. The cache now holds most of the inputs:
- benchmarks SXR8.DE (2010), EUNL.DE and IWDA.AS (2009), CSPX.L (2010), IBTM.L (2008), IGLN.L (2011);
- ES/NQ/GC/CL/ZN/6E=F daily from 2000;
- ^GSPC, ^STOXX50E, ^GDAXI.
It lacks EUR government-bond, €STR/money-market (XEON) and broad-commodity series. None of the following has been tested:
- D1 against D3 net of IBIE costs, in EUR;
- the 2008, 2020 and 2022 drawdowns, when stocks and bonds fell together;
- multi-year trend whipsaw (the R3 Monte Carlo is iid, so it cannot show this);
- the effect of EUR/USD on volatility and drawdown;
- sensitivity to the lookback period.
This is the only analysis that could overturn 'D1 best fit, D3 fallback, ~4–5.5%/yr, P(DD<10% over 5y) 0.6–0.77'.

**Follow-up**

1. New prep task: add a EUR government-bond UCITS or Bund index, €STR or XEON, and a broad-commodity series to data/ohlcv/benchmarks.
2. Write down the rule set before running anything:
   - D3: static risk-balanced book (equity, UST via ZN=F/IBTM, gold via GC=F/IGLN, EUR bonds) at ~5% volatility, rebalanced annually or on a threshold;
   - D1: each sleeve long or flat on an averaged 3/6/12-month trend (or a 10-month SMA), checked monthly, portfolio volatility target 5–6% with no-trade bands, flat sleeves held in the cash proxy;
   - benchmarks: SXR8/EUNL buy-and-hold and a 60/40, all converted to EUR via 6E=F.
3. Apply F2's IBIE Tiered and Fixed cost models plus TERs, at EUR 10K ticket sizes.
4. Report net CAGR, volatility, max drawdown, Calmar and longest time underwater. Fix the test windows in advance: 2008, 2020, 2022 and 2010–19.
5. Estimate P(max DD<10% over 5y) with a monthly-block bootstrap of the actual history instead of iid draws.
6. Add a lookback-sensitivity table to expose how fragile the specification is.
Use cached data only; no Yahoo calls apart from the prep task.

## 2. B5 drawdown breaker: five /resume overrides and a truncated drawdown

**Priority:** high. **Could change the headline:** no.

No agent note and not the SYNTHESIS records this: the −10% realized-drawdown halt (B5, src/paper_trading/entry_pipeline.py:273-298) fired, and the owner overrode it five times with '/resume ALL'. The replies in data/telegram_sent.log.1 are at 05-05 12:26, 05-06 18:36, 05-13 06:51, 05-15 18:18 and 05-18 15:55 UTC. In drawdown_overrides.json, SMART 11.3% (05-15 18:18:41Z) and CON 13.7% (05-18 15:55:13Z) match those replies to within 2 seconds.

**Observed halts (Emergency-halt SKIPs):**
- HYBRID 05-05 12:18Z, resumed 8 minutes later;
- CARVER 05-06 17:45Z;
- CON 05-18 04:14Z;
- MAX 05-22 19:43–19:45Z.

**After the resumes:** 255 entries, −2,768 net as booked. By portfolio: HYBRID 118 entries (−943), CARVER 63 (−1,414), SMART 43 (−319), CON 31 (−92).

**The drawdown signal is wrong in both directions.** B5 sums portfolio.trades. After any restart since the DB cutover, that list holds only the 100 latest DB rows and no partial legs (state_manager.py:210 → trades.py:58, limit=100).
- CARVER was halted 5 minutes after the 17:40Z cutover insert. Its last-100 view showed a 13.9% drawdown while its full ledger was +1.4% in profit.
- SMART was acknowledged at 11.3%, so its re-halt line was 16.3%. Its full drawdown reached 21.2%, but its last-100 view peaked at 13.4%, so it never halted again.
- MAX's 2-minute halt fits a false clear: last-100 8.2% against a full 16.2% (inferred).

**Further ways the check lets trading continue:** an override allows another 5 pp of drawdown, and the check is skipped when there are no positions and cash is below 70%.

**Override file:** drawdown_overrides.json was last written on 2026-07-03 at 12:39Z, while the bot was parked. It holds CARVER 10.8 and MAX 10.2, written 34 ms apart. These are probably left over from the test run (inferred). T1's leak list does not include this file, and those entries would let CARVER and MAX trade past B5 at the next restart.

**SYNTHESIS conflicts:**
- D4 says the breaker 'maps directly onto a floor rule'. As the code stands, that is wrong.
- The scorecard puts all of the 10–17% drawdowns down to the strategy.

**Follow-up**

1. Rebuild a per-portfolio B5 timeline from:
   - the readable paper_trader_v4.log 'Emergency halt' and override lines;
   - telegram_sent.log*;
   - the pause state in the daily JSON snapshots;
   - restart times taken from gaps in the snapshots.
2. Report entries and net P&L after each observed halt and each resume. Do not report a counterfactual 'saved loss'.
3. Confirm the hydration-cap mechanism and the +5 pp override path in the code.
4. Amend the SYNTHESIS:
   - Tier 1: purge data/state/pause/drawdown_overrides.json;
   - before any restart, compute realized drawdown from a DB aggregate that includes partial legs;
   - make the halt non-overridable, or allow an override only after a cooling-off period and under a written rule;
   - correct the D4 claim;
   - add the five overrides to open question 3 (kill criteria).
Scripts: work/CRIT_completeness/dd_breaker.py, b5_truncation.py, b5_observed.py (under the scratch recon dir).

## 3. Partial-exit legs understate the $ figures

**Priority:** medium. **Could change the headline:** no.

The partial-leg $ figures are understated. Every sensitivity run so far (P2, F1, F2-E) uses only the 157 legs rebuilt from position_events (04-28 → 05-27). The 77 JSON state snapshots (data/paper_trading_v4.*.daily plus both data_*backup* dirs) hold 176 unique is_partial legs.

**Missing pre-04-28 legs:** 69 legs dated before 04-28, +1,024.73 gross, have parent trades in the DB ledger: SMART 31 (+508), CARVER 26 (+364), HYBRID 11 (+137), MAX 1 (+16). Those counts match P2's unexplained bootstrap total_trades gaps exactly (HYB 11 / SMT 31 / CVR 26 / MAX 1 / CON 0).

**Validation:** the JSON also matches 75 of P2's 157 legs, which independently validates 61 of the 141 'unvalidated' ones. The 80 unmatched legs are not shown to be invalid: JSON trades_history is capped at about 100 per portfolio after each restart.

**Corrected gross:** full-position gross as booked is −1,971 counting only the 144 validated legs, and −1,144 counting all 226 legs. SYNTHESIS reports −3,904 and −2,240. Commissions on the partial legs, roughly $0.5–1.1K, are not yet deducted.

**Effect on the SYNTHESIS:** the per-portfolio $ table in §1 and the figures in §9 are wrong. SMART's gross is close to break-even and CARVER's is about +1.1K.

**Follow-up**

1. Build one position-level ledger: the 892 full closes, plus the 69 pre-04-28 JSON legs and P2's 157 legs. Charge each leg its own exit commission, on the paper model and re-priced on IBIE.
2. Re-run F1 pooled and per-portfolio gross and net, F2-E per-position %, and the §1/§9 tables.
3. Expected result (F2-E): per-trade % barely moves, so the verdict holds. The $ attribution shifts to 'the loss is roughly the fees on about zero gross'.
Script: work/CRIT_completeness/partials_from_daily.py.

## 4. Pre-window live record (CON 03-06 → 04-14) was never read

**Priority:** medium. **Could change the headline:** no.

No agent read the live record from before the window.

**CONSERVATIVE, 2026-03-06 → 04-14:** data_pre_v4db_backup_/paper_trading_v4.json.bak (2026-04-15 05:46Z) holds 235 closed trades.
- Price-based gross: −0.179% per trade (median +0.137%).
- Commissions: $585.
- Equity −6.95%; stored max drawdown 7.07%.
- 88 of the 235 trades (37%) were shorts, against about 9% in the window, so the market was more bearish.

**Other unread sources:**
- ib_live_v4.20260219_180358.pre_fix_backup: 18 IB trades on 02-18 and 02-19;
- monitor_report.log (2026-02-23, 458 KB);
- claude-web conversations that cite a March snapshot (34–55 trades per portfolio).

The SYNTHESIS repeatedly caveats 'one 4-week bull regime'. Label this as 'same family, earlier config', not as a second regime of the identical strategy.

**Follow-up**

1. Run F1's cluster-bootstrap gross, net and index-excess on the 235 CON trades, using regional-index returns from the cached 1h/1d bars and the SPY/STOXX path for 03-06 → 04-14.
2. Identify the code version that was running, with a read-only git log for those dates.
3. Report the result descriptively next to the window. Do not pool it with the window.
4. Search for pre-04-15 states of HYBRID, SMART, CARVER and MAX: OneDrive version history, the /status snapshots in telegram_sent.log.1/.2, and the claude-web conversations.
A first look agrees with the no-edge verdict (work/CRIT_completeness/peek_backups.py, peek_con_prewindow.py).

## 5. No German tax layer

**Priority:** medium. **Could change the headline:** no.

There is no German tax layer. The rules that apply:
- Abgeltungsteuer 25% plus Soli (and Kirchensteuer if applicable) on realized gains;
- Teilfreistellung of 30% for equity funds, 15% for mixed funds, 0% for bond and money-market funds;
- Vorabpauschale on accumulating funds;
- separate loss pots and the EUR 1,000 Sparer-Pauschbetrag;
- IBIE withholds nothing, so everything is self-declared on Anlage KAP.

D1 realizes gains at every switch, and its cash-sleeve income gets 0% Teilfreistellung. D3 and buy-and-hold defer their gains. D1's expected edge over D3 is only about 0–1% a year, so the after-tax ranking can flip, and so can 'beat SPY risk-adjusted' measured in EUR.

**Follow-up**

Add an after-tax module to the D1–D4 backtest (gap 1):
- per-sleeve FIFO realization;
- Teilfreistellung by fund type;
- Vorabpauschale from the published Basiszins series for 2018–2026;
- loss pots and the Pauschbetrag.
Report CAGR and Calmar before and after tax, and the D1–D3 gap. Have a Steuerberater check the assumptions (open question 5).

## 6. IBIE cost and availability facts are unresolved

**Priority:** medium. **Could change the headline:** no.

The cost and availability facts that decide whether D1 and D2 are feasible are still unresolved (verify_F2_costs_citations):
- **Xetra fee class:** do SmartRouted retail Xetra ETF orders pay lean or standard exchange fees? Under standard fees, Tiered costs about 0.176% at EUR 2.5K, so only about 2 sleeves stay under a 0.15% round trip.
- **Pricing plan:** Fixed or Tiered on the real account? The IB paper account ran on Fixed.
- **KIDs:** PRIIPs KID availability at IBIE for the named instruments (DBMF/MFEH, XEON, 4GLD/IGLN, a broad-commodity UCITS, WTEF).
- **Crypto:** spot-crypto eligibility for a German resident.

At 18–30 orders a year the cost difference is about 0.3–0.5% a year, roughly 0.05–0.1 Sharpe at 6% volatility. That is material against D1's expected excess of 2–3.5%. The number of sleeves also drives diversification and drawdown.

**Follow-up**

1. Fetch IBKR's Xetra/Eurex exchange-fee page and the Tiered pass-through notes. Record which fee class applies to SmartRouted API orders.
2. In the existing IB paper account, read the commission report for a small ETF order. Do this manually in TWS, not through the bot.
3. Look up each candidate ISIN in IBIE's product search and record either the KID or 'not available to retail'.
4. Feed the results into the cost model for the D1–D4 backtest (gap 1) as two scenarios.

## 7. Verdict labels for US and futures contradict the synthesis's own rule

**Priority:** low. **Could change the headline:** no.

The verdict labels contradict the SYNTHESIS's own rule. Rows 1 (US) and 4 (futures) say NO_EDGE, but several of their sub-cells are INSUFFICIENT_EVIDENCE. Per verify_S1_rescore_netcost_stats and verify_S1_rescore_r45net_di, an edge at least as large as costs is not excluded for:
- CME futures at intraday 4 bars to 10 days (intraday futures 10d R45 net +0.86% [+0.07, +1.83]; not replicated on daily bars);
- US daily stocks at 3–10 days;
- long-only R45 from intraday 3d and daily 5d onwards (this is market drift).

The §0 wording 'no positive predictive power at any horizon' also goes further than the verified result. The verifiers found the score inert to weakly contrarian, and could robustly exclude a cost-covering edge only up to 1 day intraday and about 5 days on daily bars, for stocks.

The decision does not change: futures cannot be traded at EUR 10K, and row 4 and §F1 already concede the point. Only the labels are inconsistent with the text.

**Follow-up**

1. Split rows 1 and 4 into tradeable sub-cells, each with its own verdict.
2. Add a minimum-detectable-edge / break-even-IC column per row, taken from S1's breakeven_ic.csv.
3. Reword §0 to: 'no evidence of edge in any family tradeable at EUR 10K; futures and US daily multi-day results are inconclusive for lack of power'.
No new computation is needed.

## 8. Portfolio rule sets never replayed on the multi-year grids

**Priority:** low. **Could change the headline:** no.

None of the five portfolios' own rule sets was replayed on the multi-year grids:
- S1 left out the SPY regime filter (SMA50/200), the sector regime, correlation, cash/heat limits, cooldown and the circuit breakers.
- SMART's A1–A5, MAX's R40 threshold and 48h exits, and CARVER's ATR + Half-Kelly + regime sizing were tested only in the 25-day live window. Power there was low (F3: the ENTERED confidence interval is about ±0.45 pp).
- The scorecard calls the HEAD v3.141.0 gates (commission_threshold 0.70%, min_profit_fee_ratio 10) 'untested; inference'.

The SPY regime filter is itself a slow trend-timing rule, which is the mechanism behind D1. A reversal of the verdict is unlikely, because the components, the gate and the filters all came out null.

**Follow-up**

1. On S1's existing score grids (work/S1_rescore/scores/*), recompute point-in-time regime_ok (^GSPC SMA50/200) and the sector flags.
2. Report pre-registered conditional IC and R45/R40 net for three cases: regime on vs off; MAX's R40 threshold; HEAD's fee gates (which markets survive, and their gross).
3. Apply Benjamini-Hochberg over that small family of tests.
The regime filter's value as a standalone strategy (SPY long/flat on SMA200 against buy-and-hold, net) belongs in the D1–D4 backtest (gap 1).

## 9. Sub-hour holds are 13%, not 48%

**Priority:** low. **Could change the headline:** no.

A contradiction nobody flagged: F2's TL;DR says '<1h holds: 48%', and F3 builds its caveat 'about 48% of live holds lasted under 1h, so sub-hour horizons matter' on it. F4 and B1 report 13%.

F2's own B4 output (line 75) shows that 117 trades were held under 1h, which is 13.1% of 892. The 47.9% is the share of those 117 that never had MFE above the IBIE round-trip cost.

From trades.parquet:
- under 1h 13.1%, under 4h 39.8%, under 24h 73.5%;
- under 1h by market: US 22.9%, Asia 17.4%, EU 4.2%, futures 6.2%.

The SYNTHESIS lists 'sub-hour horizons for the 4h/1h book' as not covered, without saying that this concerns only about 4–17% of those trades.

**Follow-up**

1. Correct F2's TL;DR and F3's caveat.
2. In the 'not covered' list in §10, state the sub-hour scope: about 13% of trades, mostly US 5m. Note that the realized ledger already includes their outcomes.
Evidence: work/CRIT_completeness/checks.py; work/F2_costs/f2_b_breakeven_output.txt line 75.

## 10. Source of the 'MAX 0.301 / SMART 0.253 …' figures

**Priority:** low. **Could change the headline:** no.

Open question 12 (where 'MAX 0.301 / SMART 0.253 …' came from) was passed to the owner, but the agents' greps excluded claude-web/ and _Legacy/ (verify_R2_github_validation.md:97).

- claude-web/conversations/2026-02-21_sesion-de-hoy_ef9c3ae9.md:11307 already quotes the ROADMAP row 'OOS Sharpe > 0 | MAX 0.30, SMART 0.25, HYBRID 0.24 | Done' on 02-21. That is before the 02-22 report, and it differs from both the 02-14 report (MAX 0.380) and the 02-15 report (MAX 0.373).
- The same conversation cites 'CPCV optimization runs (2026-02-16, 2026-02-18) updated config.yaml'.
- The old Claude Code project folder (…13_Claude-ai-tradebot) contains only memory/, so the transcripts are gone.

This narrows the source but does not settle it: probably the 02-16/18 staged runs, whose JSON output is lost.

**Follow-up**

1. Read the claude-web conversations from 2026-02-1x and 02-2x around those lines, to pin down the run, universe, mode and metric.
2. Replace open question 12 with the finding.
3. Correct the MEMORY.md and ROADMAP lines.
No computation is needed.

## 11. IB paper account state is missing from Tier 1

**Priority:** low. **Could change the headline:** no.

The Tier-1 list in the SYNTHESIS covers the 19 open paper positions and the IPC queues, but not the state of the IB paper account.

26 CARVER trades that are closed on paper still carry ib_status OPEN (16) or PENDING_EXIT (10). Examples:
- MET-FUT, 4 contracts (05-11);
- NOKIA.HE, 141 shares (05-15);
- 7267.T, 100 shares (05-21);
- a batch of 04-29 RECONCILE_CLOSE rows.

Orphan IB positions or resting bracket orders may remain. On restart they would interact with three things:
- the phantom close_ib.json requests;
- the reconciler;
- ib_async #240: orders left un-cancellable after a client-ID fallback.

**Follow-up**

1. Before any restart, check positions and open orders in the IB paper account, manually in TWS or Client Portal. Do not use the bot, per the guardrail.
2. Reconcile what you find against these 26 rows.
3. Add an 'IB side is flat' check to Tier 1.

## 12. No verdict for crypto, forex or CFD vehicles

**Priority:** low. **Could change the headline:** no.

No verdict row covers the scorer's other families or the alternative trading vehicles:
- **Crypto spot:** IBIE has offered it since 2026-03-31, and the scorer has a crypto path. Only MET-FUT was tested.
- **Forex:** 39 pairs with a carry overlay. The only evidence is the old NSGA-II overfit result.
- **Index CFDs:** never evaluated as a granular vehicle for slow strategies (R3: 'not evaluated'). Their financing cost is about benchmark plus spread, against a UCITS TER.
- **UCITS ETFs** already in today's universe.

These are unlikely to matter, given the 10% drawdown target and the EUR 10K account. But they leave open question 9 (crypto) and the CFD route without evidence.

**Follow-up**

Give each a one-line, evidence-based verdict:
- **Crypto:** score IC on BTC/ETH daily bars over 10 years once the data is added, plus a check of drawdown against the 10% limit.
- **Forex:** cite the NSGA-II out-of-sample correlation of +0.002 and the IDEALPRO minimum order.
- **CFDs:** annual financing cost against UCITS TER for a long/flat index sleeve.

Guardrail: git -C <repo> status --porcelain returned empty output (exit 0) at 2026-10-22T22:29Z. This critic only read the repo and wrote files only under recon/work/CRIT_completeness/.
