# SYNTHESIS — Tradebot recon, 2026-10-22 (agent SYN)

## Errata: read this first (added 2026-10-23)

The body below is the original synthesis of 2026-10-22, unchanged. Where it conflicts with this section, this section wins. The full critic output is in [CRITIC_GAPS.md](CRITIC_GAPS.md).

1. **Headline scope (§0, verdict rows 1 and 4).** "No positive predictive power at any horizon" claims more than the tests showed.
   - What was verified: there is no evidence of edge in any family that can be traded with EUR 10K.
   - For stocks, an edge large enough to cover costs is robustly excluded only up to about 1 day on intraday bars and about 5 days on daily bars.
   - Futures (4 intraday bars to 10 days) and US daily stocks at 3–10 days are INSUFFICIENT_EVIDENCE, because the data lack power. Futures cannot be traded at EUR 10K anyway.
   - The decision does not change. (Critic gap 7.)
2. **Dollar figures (§1 portfolio table, §3 F3, §9).** The ledger leaves out partial-exit legs.
   - In a single unverified pass, the critic found 69 legs dated before 04-28 (+1,025 gross) in the JSON state snapshots.
   - With them, full-position gross is about −1.1K to −2.0K before partial-leg commissions (about 0.5–1.1K), not −3,904. SMART is about break-even and CARVER about +1.1K gross.
   - The per-trade % verdicts are unaffected. Read the $ attribution as "the loss is essentially fees on about zero gross". (Gap 3.)
3. **B5 drawdown breaker.** This is missing from the synthesis. Claude checked it against the code and the logs.
   - `/resume ALL` was sent five times, at 2026-05-05 12:26, 05-06 18:36, 05-13 06:51, 05-15 18:18 and 05-18 15:55 UTC (`data/telegram_sent.log*`).
   - `data/state/pause/drawdown_overrides.json` records SMART at 11.3% and CON at 13.7% as acknowledged, each within 2 s of the last two resumes.
   - Each `/resume` silently acknowledges the current drawdown and allows 5 pp more (`entry_pipeline._check_emergency_halt` → `pause_manager.should_override_halt`).
   - The check is skipped when a portfolio has 0 positions and less than 70% of its initial capital in cash.
   - After any restart, `portfolio.trades` holds only the latest 100 DB rows: `state_manager` calls `trades.get_closed(portfolio=name)`, whose `limit` defaults to 100. `get_drawdown()` is therefore wrong in both directions.
   - It follows that D4's "maps directly onto a floor rule" (§6) is wrong as the code stands. In any redesign, kill criteria must not be overridable and must be computed from a full DB aggregate. (Gap 2.)
4. **Additions to Tier 1 (§7):**
   - **Test overrides.** `drawdown_overrides.json` also holds CARVER 10.8 and MAX 10.2, written at 2026-07-03 12:39:57Z, the same second as the test AAPL close requests. These are test artefacts that would let both portfolios trade past B5 at the next restart. Purge them.
   - **Phantom IPC queues.**
     - `pending.json`: 306 entries, 272 from the 07-03 test run and 34 from 2026-10-22 17:40Z.
     - `close_ib.json`: 7 entries (4 + 3).
     - `close_paper.json`: 6 entries (3 + 3).

     The 10-22 entries, and the 17:40Z pytest lines in §5 row 18, come from the pytest baseline Claude ran in this session before the recon.
   - **IB paper account.** 26 CARVER trades that are closed on paper still show `ib_execution.status` OPEN (16) or PENDING_EXIT (10), for example MET-FUT ×4, NOKIA.HE and 7267.T. Check positions and open orders manually in TWS before any restart. (Gap 11, confirmed in the DB snapshot.)
5. **Sub-hour holds.** 13.1% of trades were held for less than 1 h, not 48%. The 47.9% figure is the share of those trades whose MFE never exceeded the round-trip cost. The F2 TL;DR and the F3 caveat are wrong. (Gap 9.)
6. **Still open or not covered:**
   - **Backtest of D1–D4.** No real-history backtest in EUR, net of IBIE costs (gap 1). This is the only gap that could change the recommendation.
   - **Taxes.** No German tax layer (gap 5).
   - **IBIE facts.** The exchange-fee class and KID availability are unresolved (gap 6).
   - **Portfolio rules.** The portfolio rule sets were never replayed on the multi-year grids (gap 8).
   - **Other vehicles.** There is no verdict for crypto, forex or CFDs as trading vehicles (gap 12).
   - **Pre-window CON record.** For 03-06 → 04-14: 235 trades, gross −0.179% per trade, which agrees with the verdict (gap 4, unverified).
   - **Source of the CPCV figures.** "MAX 0.30 / SMART 0.25 / HYBRID 0.24" goes back to a claude-web conversation of 2026-02-21. They probably come from the 02-16/18 staged runs, whose output is lost (gap 10, unverified).
7. **Provenance.**
   - The agent and verifier notes cited below are in `notes/`, next to this file.
   - Not copied: the scripts and outputs in `work/` (about 870 MB including parquet) and the data snapshot.
   - They remain in `C:\Users\user\AppData\Local\Temp\claude\C--Users-user-OneDrive-Dokumente-13-Claude-ai-Personal-Tradebot\20ca5cfc-99be-4486-b6ab-7a3076fe9f95\scratchpad\recon\` and may be lost when %TEMP% is cleaned.

---

**Status:** FINAL. This is a read-only synthesis. No new computation was run: every number comes from an agent note **as corrected by its verifiers** (the verified-claims JSON). Where a verifier changed a number, the corrected figure is used.

**Inputs read:** 00_db_schema, 01_ohlcv_manifest, 02_exports_manifest, B1_fidelity, T1_tech, R1_reddit, R2_github, R3_evidence, F1_trades, F2_costs, F3_signals, F4_exits, S1_rescore, S2_recon, plus P1/P2 prep notes and the verified-claims JSON (one or two verifier verdicts per claim; three claims have no verdict and are tagged [unverified] where used).

**Prep:** OHLCV cache OK (01 manifest), DB exports OK (02 manifest).

**Tags used below:**
- [confirmed]: survived verification as stated.
- [weakened]: survived with corrected numbers or narrower scope; the corrected version is what is reported.
- [unverified]: no verifier ran.
- [prior]: literature or Monte Carlo figure, not backtested here.

**Unit warning:** "$" means the bot's USD, i.e. local price × a static registry FX rate. 91 trades were booked in NOK/SEK/EUR as if USD. Percentage returns are FX-free and carry the verdicts.

---

## 0. Headline

There is no edge to rescue. The production score has no positive predictive power for forward returns at any horizon tested, from 1 bar to 20 trading days, in any of three tests:
- **Live window:** 892 trades, pooled gross −0.115%/trade, 95% CI −0.38 to +0.14. The live-score 1-day IC is −0.037, CI −0.084 to +0.013.
- **Completed-bar replay:** 2–3 years, using the production scorer, which was verified bit-exact against 124 live-logged frames.
- **Daily bars over 10 years:** if anything the score is weakly contrarian.

**Why it lost money.** A zero-gross signal was traded about 1,550–1,690 round trips per portfolio per year. Fees were at least the size of the gross loss in every specification, about 6–7% of capital per month, and turned zero into about −0.6% per trade net. Exits, forming bars, stale paper fills, laptop downtime and the cost model were real defects, but they are second-order.

**Why it went live.** The February CPCV "ROBUST" label cannot tell a zero-edge strategy from a real one: zero-edge nulls get ROBUST in 55–100% of runs. The backtests also did not test the configuration that actually traded.

---

## 1. Verdicts per signal family / market

**Allowed verdicts:** NO_EDGE, EDGE_EATEN_BY_COSTS, EDGE_AT_UNREACHED_HORIZON, EDGE_EXISTS, INSUFFICIENT_EVIDENCE.

**Rule applied.** EDGE_EATEN_BY_COSTS requires a positive gross. Gross is ≈0 or negative for every live family, so "fees > zero gross" is classed NO_EDGE.

**Effective N for the live sample.** 892 trades collapse to 609 symbol-direction clusters, then to 410 union clusters once same-scan batches are merged, spread over 30 entry days. ICC-based N_eff is about 130–370 depending on the clustering. The five portfolios share one scanner and behave like about 2.5 independent paths.

**Biases that favour the score — the null holds anyway:**
- The S1 replay window (2023-10 → 2026-10) overlaps the period on which parameters and the watchlist were selected: the Feb-2026 CPCV, run on about 12 months of data, and the backtest-picked "validated" symbols.
- The universe is today's survivors.

| # | Family / market | Verdict | Confidence | Effective N | Basis (claims) |
|---|---|---|---|---|---|
| 1 | **US stocks, 5m** (live: 313 US + 28 US-listed ADRs) | **NO_EDGE** | medium | Live: 341 trades, ~244 clusters, ~30 days. Replay: 5m 39,896 decisions / 113 series / **55 sessions** (Aug–Oct 2026; Yahoo has no 5m in the live window). 1h proxy: 106,345 decisions / ~699 sessions (2024-01 → 2026-10). | **S1-US [weakened]:**<br>• 5m pooled IC: 1 bar −0.039 [−0.068, −0.011] (short-term reversal, i.e. the score points the wrong way); 24 bars +0.012; 1d −0.048 [−0.110, +0.010].<br>• R45 net −0.22% at 1 bar (robust). At 1d it depends on the grid offset (−0.06 to −0.65%).<br>• 1h over 2.8y: IC +0.003 to −0.049, BH 0/48; R45 net −0.19% [−0.22, −0.17].<br>**F3-gate [weakened]:** US 4h +0.134% raw, below the 0.20–0.23% round trip; that is long beta (excess +0.13%, BH q≈0.45).<br>**B1/R2 [weakened]:** never validated on 5m as traded; only 60-day in-sample screens covering 14 of 114 symbols.<br>**Live:** net −1,436 $, −4.21 $/trade [−7.15, −1.27]. |
| 2 | **EU / UK stocks, 4h** (live 337 = 288 EU ex-UK + 49 UK) | **NO_EDGE** | high | Live: 337 trades; N_eff 43–186 (day / symbol / cluster). Replay: 147 series × ~2.9y (~140 weekly blocks). Daily 10y: ~121 monthly blocks. | **S1 [weakened, direction strengthened]:** european intraday \|IC\| ≤ 0.018 at every horizon. Daily EU 5/10/20d −0.032 / −0.031 / −0.068, CI excludes 0: contrarian market timing, no BH survivor.<br>**F3-gate [weakened]:** 4h signed return before costs EU −0.150% [−0.302, −0.014], UK −0.139% [−0.274, −0.009].<br>**B1-cost [weakened] / F1:** the EU gross loss cannot be told apart from 0. EU was the largest loss bucket in every specification, through fees × trade count. |
| 3 | **Asian (+ EM) stocks, 1h** | **NO_EDGE** | medium-low | Live: 109 Asian + 24 EM entries. Replay: 27 + 3 series × ~2.9y. | **S1:** asian ICs −0.012 to −0.098 (1d −0.034 [−0.067, −0.004], contrarian).<br>**F3:** asian 4h xs IC +0.138 [−0.02, +0.27], not significant.<br>**F1:** APAC gross −815 $.<br>**Caveat (S2 revisions verifier):** live often kept the Asian session-opening bar, which today's data and the replay drop, so the replay differs from live on about half of Asian frames.<br>**EM:** "MTN" is actually Vail Resorts (NYSE), not MTN Group. |
| 4 | **CME micro futures (+ MET-FUT)** | **NO_EDGE** | medium | Live: 81 trades; ~10 lumpy trades dominate the $ figures. Replay: 35 de-duplicated series × ~2.4y. | **S1:** futures IC ≈ 0 (10d +0.088 [−0.025, +0.179], not significant). CS 10d +0.100 flips sign under another thinning.<br>**F3:** gate point estimates negative at 1h–3d.<br>**F2-di [weakened]:** futures gross +0.115% [−0.255, +0.526]. The positive part is all MET (+0.20%, flips sign between halves); CME is −0.022%.<br>**F1:** CARVER's +$725 comes from 3 TARGET trades.<br>**Power caveat:** costs are ~0.04% round trip, so an edge just large enough to cover them (break-even IC ≈ 0.010) cannot be strictly excluded.<br>**Moot at EUR 10K anyway:** one MES = 3.5× the account and 44% of account vol (F2). |
| 5 | **Index CFDs** | **NO_EDGE** | low-medium (certain it is untradeable; low confidence on predictiveness) | 0 live trades; 80,651 live scans. Replay: 10 near-collinear indices × ~2.9y. | **S1-gate [weakened]:** the CFD scorer's maximum \|score\| over 80,651 live scans was 40.03, so it never passes the 45 gate.<br>**S1:** CFD IC 5d −0.125, 20d −0.207 (contrarian, no BH survivor).<br>**S1-fidelity [confirmed]:** the CFD path is not verified end-to-end (VIX z-score approximated). |
| 6 | **Score components** (trend, momentum, volatility, volume, mean-reversion) | **NO_EDGE** | medium-high | Same replays (≈117k intraday / 71k daily decisions). | **S1-components [weakened]:**<br>• Paired bootstrap: component significantly stronger than the composite in 0/70 cells.<br>• BH: 0/184 intraday, 0/175 daily.<br>• Trend / momentum / volatility / volume weakly negative; reversion weakly positive (Asia, CFD, US 5m, daily EU).<br>• Pooled \|IC\| < 0.07, but 42 thin per-group cells exceed it. |
| 7 | **Entry gate and filters** (score ≥ 45, quality, sector, commission, capacity) | **NO_EDGE** | medium | 25 entry dates; 317 entered gate-passing rows. | **F3-threshold [confirmed]:** no jump at 45 (1d +0.06% [−0.09, +0.20]; regression discontinuity −0.02 [−0.33, +0.31]). The quality gate is redundant above 45.<br>**F3-filters [weakened]:** entered vs capacity-skipped longs −0.03 pp [−0.51, +0.39]; entered shorts −0.67 pp [−1.63, +0.01]. The sector-short block's value is beta. |
| 8 | **Exit-rule variants** (stops ×0.5–2, no breakeven, no calendar, signal reversal, v3.141.0 breakeven) | **NO_EDGE** | medium | 563 trades, 267 clusters, 21 entry days. | No variant rescues the strategy.<br>**F4-replay [weakened]:** 22 variants; none survives BH; no variant's point estimate is net-positive. In 20/22, the upper bound of the improvement is ≤ +0.24 pp, below the +0.29 pp needed at a 0.25% round trip. |
| 9 | **"Edge at a horizon the exits never reached"**, ≤ 5 sessions | **NO_EDGE** | medium-high | 25 days (1d), ~8 periods (3d), 5 (5d). | **F3:** IC ≤ 0 at 1h–3d.<br>**S1:** no positive IC up to 20d.<br>**F4-timing [weakened]:** returns from the actual entries ≈ returns from random later moments in the same names (+0.09 [−0.04, +0.21]); vs a random same-venue stock ≈ 0 at H5. |
| 10 | Same hypothesis, **10–20 sessions** | **INSUFFICIENT_EVIDENCE** | low | Live: 2–3 independent periods at 10d. | **F4 [weakened]:** H10 +2.92% gross is drift. Volatility-matched selection is +0.44 to +0.56 [−0.67, +1.62]; the sign depends on the window.<br>**S1-netcost [weakened]:** daily 10d R45 net −0.13% [−0.37, +0.11] when both grid phases are pooled, so not excluded. Point estimates are ≤ 0. |
| 11 | **Daily contrarian timing of the composite** (post-hoc lead) | **INSUFFICIENT_EVIDENCE** | low | ~120 months, ~40 quarters. | **S1-stats [weakened]:**<br>• Daily 10d IC −0.023 [−0.043, −0.004]; 17/21 half-years negative.<br>• The market-level timing component is −0.10 at 5–10d, strongest in EU / EM / CFD; US ≈ 0.<br>• No BH survivor; never tested net of costs. |
| 12 | **US 5-minute reversal** (contrarian reading at 1 bar; lead) | **EDGE_EATEN_BY_COSTS** | low | 55 sessions. | **S1-components [weakened]:**<br>• IC −0.039 at 1 bar. Per-bar break-even IC is 0.157 [0.147, 0.167], ~4× the observed effect. Net ≈ −0.10% per bar after a 0.20% round trip.<br>• At next-bar execution the contrarian side has a small positive gross (≈ +0.02% per 5-min signal), concentrated in the 09:30 opening bar.<br>• It disappears with one more bar of delay, and is not significant without the opening bar. Likely opening-bar microstructure. |
| 13 | **Portfolios** CON / HYB / SMT / CVR / MAX (shared scanner) | **NO_EDGE** | high (pooled); low per portfolio | ~2.5 independent paths. Per-portfolio MDE 0.42–0.60%/trade. | **F1-slices [confirmed]:** 0/49 slices survive BH. MAX is the most negative (excess q_BH 0.011 with union clusters, not robust to day clusters).<br>**F1-best [weakened]:** CARVER at real IB fills is −0.06% [−0.59, +0.47].<br>**F2-break-even [weakened]:** after IBIE costs, only HYBRID and MAX are individually shown to lose. |

**Live results by portfolio** (gross $, F1):

| Portfolio | Gross $ |
|---|---|
| HYB | −1,483 |
| SMT | −1,145 |
| MAX | −871 |
| CON | −642 |
| CARVER | +237 |

This order is not robust to the unvalidated partial-exit legs, and the corrected verdicts above do not depend on it.

---

## 2. Scorecard against the agreed success definition

| Criterion (the owner) | Status | Evidence (corrected) |
|---|---|---|
| (1) Evidence-based verdict on edge after costs, out of sample | **ANSWERED: no edge** | Section 1. Live window plus S1's out-of-sample replays (2–3y intraday, 10y daily) with a scorer verified bit-exact. |
| (2a) Smooth paper equity curve | **FAIL** | Up days were 19–29% of weekdays. Naive annualised Sharpe was about −3 to −11, depending on specification (28 days, descriptive; 95% intervals ±4–5; CARVER's interval includes 0). |
| (2b) Max drawdown < 10% | **FAIL, all 5 portfolios; SMART and CARVER borderline** | **Snapshot (mark-to-market) curve, 04-28 → 05-27, FX-corrected daily close:** CON −17.0%, HYB −15.3%, SMT −10.4%, CVR −10.1%, MAX −12.1%.<br>**At 5-min resolution:** −17.7 / −16.1 / −11.1 / −13.1 / −13.4%.<br>**Combined 5 × $10K:** ≈ −11.6%, max DD ≈ −12 to −14%; −9.9% before fees.<br>**Trades-only curve:** CARVER does not breach once partial legs are added. [F1-equity, weakened] |
| (2c) Beat SPY risk-adjusted | **FAIL** | **Benchmarks, 04-14 → 05-27:** SPY +8.06% (max DD −1.9%), N225 +12.3%, DAX +4.7%, STOXX50E +1.4%, FTSE −1.0%.<br>**Combined 5 × $10K book:** about −12% to −16% over the window. That is −16.3% on the ledger; on snapshot equity it is −14.5% raw, or ≈ −11.6% FX-corrected and step-adjusted.<br>**By portfolio, end-of-window snapshot equity, raw (02 manifest):** CON −14%, MAX −16%, SMART −12.5%, HYBRID −25%, CARVER −5%. HYBRID and CARVER include unexplained 7267.T equity steps of −557 and −703. CARVER is ≈ 0% if the estimated partial legs are counted. |
| (3) If no edge, change approach without attachment | **TRIGGERED** | Neither exit tuning nor v3.141.0 can fix a zero-gross signal (F4; F2 break-even). |
| (4) Paper until (2) holds, then one EUR 10K IBIE account | **NOT REACHED, and the gate is statistically weak as written** | A 12-month "Sharpe > SPY and DD < 10%" gate passes 25–39% of zero-edge strategies, and 51–72% if the best of 5 portfolios is promoted. Paper can verify implementation; it cannot prove edge within any practical horizon unless the true Sharpe is ≥ ~1.5 (R3-track [weakened]). |
| "Excellent" = 15–25%/yr with 10–15% max DD | **Not attainable on current evidence** | With a true net Sharpe of 0.5–0.7, max DD < 10% (P≈0.7–0.8 over 5y) caps expected return at **~4.6–6.5%/yr**. At the best families' realistic Sharpe of 0.35–0.6 it is **~4–5%**, and ~2–4% if idle cash earns IBIE's 0%. 15%/yr with DD < 10% needs a net Sharpe of **~1.4–1.6**. At Sharpe 1.0 and 15%/yr: median 5y max DD 15.6%, P(DD < 15%) = 0.44. (R3-maxdd [confirmed ×2]) |
| Current HEAD config v3.141.0 | **Untested live (0 trades since 2026-05-27)** | *Inference:* its Tier-1 changes cut trade count, and EU stocks are blocked by design through commission_threshold_pct. That can shrink the loss rate, but it cannot create a gross edge none of the markets shows. Its breakeven change reaches ~11–21 of 892 trades (F4-be145). |

---

## 3. Top findings, ranked by importance (verified claims only)

### F1. The score has no predictive power at any horizon. There was no edge to lose.
Status: [confirmed in direction; S1 figures weakened, which made the null stronger]

**Replay set-up.**
- The production scorer was run on completed bars with the live dispatch. It reproduces the live logged score exactly on all 124 frames that live actually scored.
- Coverage: 117,546 intraday decisions (2023-10 → 2026-10), 71,140 daily decisions over 10 years, plus US 5m and US 1h runs.

**Results.**
- Pooled rank IC is about 0 to slightly negative from 1 bar to 20 days, with no peak at any horizon.
- Benjamini-Hochberg (BH): 0/184 intraday cells and 0/175 daily cells survive.
- R45 signals beat the same-timestamp cross-section by about 0 (daily longs at 10d: +0.003% [−0.13, +0.15]).
- Long returns are market drift, if anything slightly below it.

**The live window agrees.**
- F3 primary test: 1d IC −0.037 [−0.084, +0.013]. In 12% of the "1d" rows the window was really 4–11 h. Dropping those rows gives −0.046 to −0.053 (p ≈ 0.08); repairing them gives −0.033 to −0.039.
- F1 pooled gross: −0.115% per trade [−0.38, +0.14]. Corrected for dividends and stale entries: −0.088% [−0.32, +0.14].
- 0 of 49 pre-registered slices survive BH.

**Costs.** At realistic IBIE costs, an edge as large as the cost is ruled out robustly from 1 bar to 1 day intraday and from 1 to ~5 days on daily bars (net ≈ −0.21 to −0.25% per signal, long and short pooled). It cannot be ruled out for low-cost futures or for US daily stocks at 3–10 days, because the data lack power. The point estimates there are about 0.

### F2. The validation that put the strategy live cannot tell a zero-edge strategy from a real one
Status: [confirmed core; provenance weakened]

- **What "ROBUST" means.** A combo is ROBUST if it is not flagged by an IS/OOS ratio check and has positive $ PnL in at least 3 of 5 purged folds. The sign of the Sharpe never enters. The "CPCV" is C(5,1), which is a single López de Prado path.
- **How the winner is picked.** It is the combo with the highest per-trade, non-annualised test-fold Sharpe among 5,184–15,552 combos per portfolio (49,896 per run; 80,514 in the 02-14/15 runs).
- **Null test.** Grids with zero edge, run through the repo's own code, come out ROBUST in 18–20 of 20 runs, and in 55–100% across correlation settings.
- **On-disk report.** The 02-22 report labels CON (−0.035), CARVER (−0.070) and HYBRID (−0.033) ROBUST.
- **Where the live parameters came from.** Mainly the staged runs of 02-23 (commit 2de1814) and 02-16. Those runs select in-sample over the same 5 windows, on gross price-only returns, with VIX fixed at 20 and no ROBUST/OK label. Their JSON output was gitignored and is lost.
- **Missing safeguards.** No readable revision contains a deflated Sharpe ratio (DSR), probabilistic Sharpe ratio (PSR) or probability of backtest overfitting (PBO).
- **Unsourced figures.** The background "MAX 0.30 / SMART 0.25 / HYBRID 0.24 / CON 0.09 / CARVER 0.05, all ROBUST" exists only in Claude's auto-memory and in ROADMAP. No file reproduces it.

### F3. The money was lost to turnover × costs on a signal with zero gross edge
Status: [confirmed direction; magnitudes weakened]

**The ledger.**
- Gross −3,904 $ as booked (−3,426 FX-corrected).
- Fees 4,229, which is a lower bound. Including partial-leg fees and entry fees on open positions, about 5.0K was actually incurred.
- Net −8,133.

**Fees versus gross.**
- The 95% CI for gross includes 0 (cluster bootstrap: −8.5K to +0.7K).
- Fees are at least the size of |gross| in every specification (1.08× to 2.86×).

**Turnover.**
- 4.25–4.6 round trips per portfolio per calendar day, about 1,550–1,690 per year.
- Fee drag is 6.1% of capital per month on the ledger and about 7.3% with the missing legs, i.e. about 70–90% per year.

**Where the fees landed.** 69% fell on EU and UK trades, which were 38% of all trades. The cause is the paper EU fee tier added on 04-29: its median cost jumped from 21 to 124–127 bps, and that figure already includes modelled spread and slippage. The concentration is a modelling artefact, not a feature of those venues.

**Re-priced on IBIE.**

| Pricing | Net per trade |
|---|---|
| Tiered | −0.335% (borderline with day clusters) |
| Tiered + measured slippage | −0.44% [−0.83, −0.06] |
| Fixed | −0.42% [−0.81, −0.03] |
| Real bot ticket size (~EUR 1,100) | −0.43% [−0.81, −0.08] |

Cheaper execution would have cut the loss by about 30–47%. It would not have turned it positive.

### F4. Reset the success target and the paper gate before redesigning
Status: [confirmed]

- **Return ceiling.** Keeping max drawdown below 10% limits return to about 4.6–6.5%/yr at Sharpe 0.5–0.7, and about 4–5% at the realistic 0.35–0.6. Reaching 15%/yr would need Sharpe ≈ 1.4–1.6.
- **Paper trading cannot confirm an edge.**
  - The minimum track record length (MinTRL) is 5.5 years at Sharpe 0.7 with 50% power, and 12.6 years at 80% power.
  - A 12-month gate lets through 25–39% of zero-edge strategies, and 51–72% if the best of 5 is promoted.
- **No precedent found.** No evidenced retail source in R1/R3 shows 15–25%/yr with under 15% drawdown over several years, net of costs. This is absence of evidence, not proof of impossibility.

### F5. Exits, timing, calendar rules and v3.141.0 are not the problem
Status: [weakened magnitudes; direction holds]

**Exit variants.**
- Replays of 22 exit variants: none rescues the strategy, and none survives BH.
- Point estimates are ≤ 0.16 pp in the main specification and ≤ 0.26 pp in the alternative specifications.
- Every variant is net negative.

**Holding longer.** Longer holds only pick up drift: H10 +2.9% gross is beta in a window where SPY rose 8%.

**Entry timing: zero skill.**
- The bot bought after its own intraday run-up, about +0.9% above the session's earlier bar opens.
- Its forward returns match those of random later moments.
- F4's earlier "worse than random" result was an artefact of a placebo built from bars before the signal.

**v3.141.0 breakeven change.**
- Its premise was "145 losers reached +0.5–1.0% and then took the full stop". In fact 91 of those were trailing exits: fee-only scratches carrying 22% of the dollars. Only 16 were full stops.
- The change newly arms about 11–21 trades, worth at most about $485–717.
- The CHANGELOG's "losers' median MFE 0.80%" only holds if the 132 losers with zero MFE are left out.

**Calendar exits.**
- They are 28.6% of trades, not about 23%.
- FX-corrected, they account for about 49% of the net loss, but that is rule selection: the Monday–Thursday −2% protective close behaves like a stop-out.
- FRIDAY_CLOSE is about 0 gross, so its net loss is just the fees.
- In the replay the effect is about 0 (+0.02 / +0.01 once the LSE bad ticks are repaired).

### F6. Backtest and live data fidelity were poor, but that is second-order (details in §4)
Status: [confirmed/weakened]

**Incomplete bars were common.**
- Share of scan time spent on a frame whose last bar was incomplete: EU 42–50%, futures 70–77%, Asia ≥34% (about 57–78% once Yahoo's revised zero-volume opening bar is reconciled), EM 85–87%, CFD 19–28%.
- 4h frames stayed frozen for up to 4 hours by the cache TTL.
- The Yahoo EU feed is delayed by about 15 minutes.

**They did not drive the losses.**
- Only about 6–10% of 1h/4h entries would fail the gate on completed bars.
- Entries that also qualify on completed bars carry 85–94% of the 1h/4h loss.
- EU, the biggest loser, has 2 of 337 such entries.

**Stale paper fills.**
- Until commit 9977295 (04-29), paper EU fills used the scan-time bar close.
- That explains about 77% of CARVER's paper-vs-IB gap: −0.55 pp per trade before the fix versus −0.15 pp after.

### F7. EUR 10K at IBIE severely limits turnover and instruments
Status: [weakened; direction robust]

**Turnover ceiling.**
- A cost budget of 25% of a 2.7–4.5% edge is 0.68–1.12%/yr.
- That allows about 8–25 round trips per year on EUR tickets, and about 22–90 on US stocks held in USD (sensitive to spread).
- The bot ran at 20–200× that.

**IBIE commissions and taxes.**
- Tiered: 0.05%, minimum EUR 1.25, plus exchange fees. It is unresolved whether Xetra charges the lean or standard fees; with standard fees Tiered costs about 0.176% at EUR 2.5K.
- Fixed: 0.05%, minimum EUR 3. The IB paper account ran on Fixed.
- Taxes on buys: UK 0.5%, France 0.4%, Italy 0.2%, Spain 0.2%.
- The first EUR 10K of cash earns 0%, so idle cash would have to sit in a money-market UCITS ETF.

**Micro futures.**
- One MES contract is EUR 34.7K notional, equal to 44% of the account's annual volatility.
- No diversified micro book fits a ~6% volatility budget.
- Only tiny contracts fit a single lot: MET, MCD, MZC, M6B, M6A, and E-nano / Spot-Quoted. Their PRIIPs/IBIE availability is unverified.

**Other products.**
- IBIE has offered spot crypto to eligible EEA retail clients since 2026-03-31. German eligibility is unverified.
- US-domiciled ETFs are blocked.

### F8. Operational blockers must be fixed before any restart, even on paper
Status: [confirmed/weakened]

**The test suite writes into production IPC.**
- 306 phantom notifications are queued and will be sent about 10 s after the next Telegram daemon start.
- Phantom IB and paper close requests are also queued.
- The TTL guards fail open.
- Module-level StateStores bypass the PROJECT_ROOT patch the tests rely on.

**No local hooks are running.** core.hooksPath points to a deleted path, so all 12 local hooks have been silently off since the repo moved.

**CI has been red since 2026-07-03.** Causes:
- a time-bomb test;
- ruff 0.16 stabilising new rules;
- pandas 3.1.0 typing drift;
- dependencies pinned with floors only, and no lock file.

**Downtime was not what caused the loss.**
- Laptop uptime was 69%, lost to standby (half lid-close, half idle). A Windows Update reboot killed the bot on 05-27.
- 79% of the loss fell in weeks with 93–96% weekday uptime.
- The five-month stop was the owner parking the bot.

**IBC.** IBC was retired on 2026-09-01. Installed: 3.23.0 with TWS 1037; TWS ≥ 10.48 needs 3.24.2.

**OneDrive.**
- Dehydrated `.git` objects cause git `mmap` failures.
- There are conflict copies.
- A second Windows profile ("lacomax") syncs the same folder and ran pytest on 07-03.

---

## 4. Backtest-fidelity verdict

**Verdict: LOW fidelity and NO statistical validity. Neither changes the conclusion.**

### The engines did not test what traded
| Gap | What the backtest did | What live did | Status |
|---|---|---|---|
| US timeframe | 1h in every multi-month backtest (backtest_production_v2, CPCV standard + staged, NSGA-II) | 5m. Only 60-day in-sample 5m screens existed (Jan 2026 selector: 16 of 387 symbols; 59 of the 341 live 5m trades) | [weakened, core confirmed] |
| EU/UK costs | US IBKR tier until 2026-04-29; staged objective gross of fees | Real IB commission ~3× the old paper tier (Fixed EUR 3/side minimums). All-in ~4.8–6.2× on 23 CARVER trades, mostly fills and stale prices. The "8×" figure was an FX booking artefact | [weakened] |
| Calendar exits | None in any engine (unified, production_v2, CPCV) | 28.6% of exits, mostly the Mon–Thu −2% protective close | [confirmed code; attribution weakened] |
| Exit/fill model | Unified engine exits only on bar closes and never reads highs/lows. It fills at the signal-bar close, has no session-time blocks, and drops all shorts (live had 80). Standard CPCV touches highs/lows but fills exactly at the stop on gaps and has no 4.5 ATR floor | Exits at tick level every ~4.3 min. Stops re-anchored to the live fill at 4.5 ATR (EU). 10–11% of EU trades opened and closed inside one 4h bar | [weakened] |
| Live-only gates | Absent: commission threshold, min profit/fee, max risk at stop, sector regime, dynamic correlation, signal-aware hold. CFDs scored with the generic scorer | Active | [confirmed] |
| Live data path | Completed bars | Forming bar plus 4h cache TTL: 3.2% live-only flips on fresh EU snapshots; 6–10% of 1h/4h entries | [weakened, second-order] |

### The validation statistics cannot detect overfitting
Details are in finding F2. In short:
- selection happens on the test folds;
- staged mode is purely in-sample;
- the Sharpe is per-trade and not annualised;
- the ROBUST label ignores the sign of the Sharpe;
- the bootstrap CI comes from 5 path values;
- a zero-edge null is labelled ROBUST in 55–100% of runs.

### The repo's own engine was already negative
Post-fix, 3 months, self-reported in CHANGELOG v3.137.4 and not reproduced here: all 5 portfolios negative.

| Portfolio | P&L |
|---|---|
| MAX | −448 |
| HYB | −945 |
| CON | −921 |
| SMT | −1,528 |
| CVR | −1,647 |
| Total | ≈ −5.5K, max DD 12–21% |

The often-quoted "HYBRID −2,965 / 29.7%" is the pre-fix figure.

### Tier-2 honesty fixes were never shipped
None of these is implemented: forming-bar drop, Friday gate, backtest EOD/fill honesty. No backtest code has changed since 205f6fd (2026-05-06).

### Why this does not change the verdict
S1 replayed the production scorer on completed bars with next-bar entry, which is exactly the forming-bar fix, and found no edge over 2–3 years. A faithful backtest would have revealed that there was no edge. It would not have found one.

### Consequence for the redesign
Any future result must come from a rebuilt validation layer before it is trusted:
- nested selection in both modes;
- CSCV/PBO;
- DSR with an effective N;
- daily annualised Sharpe against a EUR UCITS benchmark;
- a per-venue IBIE cost model including taxes;
- next-bar fills;
- pre-registration.

---

## 5. Contradictions between agents and how they were resolved

| # | Contradiction | Resolution (source) |
|---|---|---|
| 1 | The brief says "Feb CPCV rated all 5 ROBUST (MAX 0.30 …)". The on-disk reports disagree. | The 02-22 report shows CON/CARVER/HYBRID negative yet labelled ROBUST, and MAX labelled "OK". The 0.30-type figures exist only in Claude's memory and ROADMAP. **The disk wins** (B1, R2, R3 verifiers). |
| 2 | The brief says "~23% Friday/EOD exits"; B1 says 28.6%. | 28.6% (255/892). The brief counted only the top labels; there are 14 label variants. |
| 3 | T1 says the 4h score is frozen for up to 4h. B1 says the scorer re-scores the forming bar every scan. | Both are true: the scorer re-runs every scan, but on a cached frame that stays frozen until the TTL expires (T1 staleness verifiers). |
| 4 | Real EU cost: B1 says "8×" ($18.04 vs $2.24), R1 says "38 bps", F1 says "$954 IB vs $574". | 8× is an FX booking artefact (NOK 49 booked as $49; GBP at the pence rate). The 38 bps mixes pre-PR55 paper rows. The $954 is a units artefact, withdrawn by F1. Corrected figures:<br>• The IB paper account ran on Fixed minimums.<br>• IB commission is ~3× the old paper tier.<br>• Real EU commission is ~42–61 bps per round trip at $1.2–1.5K tickets (median ~70 bps on the 18 trades with IB fees in the ledger).<br>• Real all-in cost has a median of ~67 bps, against the model's ~114–128 bps after 04-29. |
| 5 | Where the live parameters came from: B1/R2 say the v3.80.0 02-22 staged run. | Mostly the 02-23 (2de1814) and 02-16 staged runs. The 02-22 lines were replaced within ~23 h. The mechanism is the same: in-sample selection on gross returns. |
| 6 | R3 says the CPCV figures were statistically uninformative because the record was too short. | That is a units error: the figures are per-trade. In their own units they were "significant", and live results contradict them. They are still not evidence, but because of selection on test folds, a single 12-month regime and dependent trades. |
| 7 | F4 says entry timing was worse than random. | An artefact of a placebo built on bars before the signal. Against random later moments the result is ~0: zero timing skill. The bot bought after its own run-up. |
| 8 | F1 says calendar exits are 55% of net loss. | 49% after FX correction, and mostly rule-selected (the −2% protective close). The replay effect is ~0. Do not use this as a headline. |
| 9 | S1 says the IC is flat and half-year ICs flip sign. | Daily 10d IC is stably negative (17 of 21 half-years): weak contrarian market timing. Flips only hold at short horizons. |
| 10 | S1 says an edge ≥ cost is excluded from 1 bar to 10 days. | Robust only up to 1d intraday and ~5d daily, long and short pooled. Not robust for daily 10d (grids pooled), futures or US daily. |
| 11 | T1 says 31% downtime means the paper record does not evaluate the strategy. | Downtime does not explain the losses: 79% of the loss came in weeks with 93–96% weekday uptime. The five-month stop is the owner parking the bot. |
| 12 | F1 says every portfolio breached 10% drawdown, citing the trades-only curve (CVR −12.2%). | On the mark-to-market curve all 5 breach, SMT/CVR only by 0.1–0.5 pp. On the trades-only curve CVR does not breach once partial legs are added. Combined: ≈ −12%, not −16.3%. |
| 13 | Micro futures: R3 says only 1OZ/M6A/M6E/10Y/FSXE fit; F2 says only E-nano/Spot-Quoted fit. | Both lists are incomplete: MET, MCD, MZC, M6B, M6A, MJY and others also fit one lot (PRIIPs status unverified). The robust part is that no diversified micro book fits ~6% vol. Micro 10Y rolls monthly. |
| 14 | F3 says 79% of skips were capacity rationing. | 79% is the share of first failing checks. Capacity was actually the binding constraint on ~45% (21% for shorts). |
| 15 | B1 reports 12.1% forming-bar flips; S2 reports 7.1% of rows and 6.9% of entries. | B1's 12.1% was mostly a pairing artefact: 3.2% on fresh EU snapshots. S2 covers all 1h/4h classes, where non-EU is worse. These are consistent: EU is low (0.6% of entries), Asia/futures/EM higher. |
| 16 | B1 says unvalidated post-expansion symbols lost more. | In FX-free % terms there is no detectable contrast: −0.63% vs −0.60% per trade. Both groups lose. |
| 17 | R1 says Carver's 0.01 SR cost cap was exceeded. | Unit mismatch: the cap is per one-way trade, and the best EU setup sits just below it. The robust point holds: Tradebot exceeded Carver's speed limit by more than 10×. |
| 18 | Pytest lines in the production log on 10-22 looked like a guardrail breach (T1 verifiers). | They are stamped 17:40Z, and the workflow agents started at 18:49Z or later. They predate this recon (another Windows profile, "lacomax", produced the 07-03 lines). Not a breach. |
| 19 | R2 says "IBC final release 3.24.2; 4.0 never shipped". | 3.24.2 is the latest interim release. 4.0 had not shipped as of 2026-10-22. The maintainer notes that TWS/Gateway now have a built-in auto-restart. |

---

## 6. Redesign directions: a shortlist for the next conversation, not designs

**Read this first:** every return, Sharpe and drawdown range below is a **[prior]**, built from published research, live index records and R3's Monte Carlo. Nothing was backtested in this recon: R3 ran before the OHLCV cache existed. The Monte Carlo assumes iid returns, so the multi-year droughts typical of trend-following would make real drawdowns worse than shown. German taxes (Abgeltungsteuer, Teilfreistellung, Vorabpauschale) are not modelled. Instrument names are examples only; check each ISIN and the KID at IBIE.

**What all four directions have in common:**
- **Cadence:** monthly or slower.
- **Instruments:** UCITS ETFs only, plus a money-market UCITS ETF for idle cash (IBIE pays 0% on the first EUR 10K).
- **Order size vs number of sleeves:** this is a trade-off at EUR 10K.
  - Round-trip cost falls to about 0.10–0.15% only for orders of at least EUR 2–2.5K on Tiered, or about EUR 6K on Fixed.
  - Smaller tickets cost more. Xetra UCITS ETF orders cost about 0.26% at EUR 1K and 0.135% at EUR 2K on Tiered, and 0.60% / 0.30% on Fixed (F2).
  - Fewer sleeves meet the cost floor. 5–8 sleeves at EUR 1–2K each pay about 0.14–0.26% (Tiered) or 0.30–0.60% (Fixed) per round trip.
  - Expect about 5–40 orders per year.
- **What is reused:** IB execution, the DB, Telegram and the dashboard.
- **What is not reused:** the scanner and the score.
- **Operations:** at this cadence the laptop does not need to be up 24/7 and IBC supervision stops being critical.

| # | Direction | Why (evidence) | Expected [prior] | Cost at EUR 10K | Reuses | Main risk |
|---|---|---|---|---|---|---|
| D1 | **Multi-asset long/flat trend on UCITS ETFs, vol-targeted.** 5–8 sleeves: world equity, EUR govt bonds, UST UCITS, gold ETC, broad commodities. Each sleeve is long or flat on a slow trend rule, rebalanced monthly. Portfolio vol target about 5–6% with no-trade bands; flat sleeves sit in a money-market ETF. | Faber QTAA out-of-sample 2006–16: 4.88%/yr, 6.55% vol, Sharpe 0.59, max DD −9.45% (gross of costs and taxes, monthly data; CC_R3).<br>Faber timing on US stocks 2006–16: Sharpe 0.80 vs 0.45 and max DD −16.7% vs −51%, but it lagged stocks in 6 of 8 years after 2009.<br>Hurst-Ooi-Pedersen time-series momentum: net Sharpe 0.76 over 1880–2016, 0.41 over 2010–16. | Net Sharpe about 0.35–0.6.<br>About 4–5.5%/yr total pre-tax, including about 2% from the money-market ETF.<br>Median 5-year max DD about 7–9%; P(<10%) about 0.6–0.77.<br>Candidate Calmar about 0.44–0.79 (CC_R3). Beats SPY on Calmar only in windows that include a crash: S&P Calmar 2014–26 ≈ 0.58 falls inside the candidate's range. Unlikely to beat SPY on Sharpe against 2010–26 (≈ 0.84 over 2014–26). | About 18–30 orders/yr, so about 0.23–0.84%/yr including money-market legs, plus TER of about 0.2%. This assumes small tickets of about EUR 1.7–2.5K (R3: 6 sleeves × EUR 1,667; F2: 4 sleeves).<br>Tiered vs Fixed is unresolved: under Xetra standard fees, Tiered allows only about 2 positions below 0.15%.<br>Deutsche Börse ETF L1 data is waived. | IBExecutor / ib_async order path, DB tables, StateStore, config dataclasses, the realized-DD breaker, Telegram, dashboard | **Specification fragility:** GEM with a 9- vs 10-month lookback returned 43% vs 146% over the same period.<br>**Whipsaw:** multi-year whipsaw droughts.<br>**Low return:** absolute return is far below the 15–25% wish.<br>**Short history:** UCITS histories are short and need index proxies. |
| D2 | **D1 plus a 10–20% UCITS managed-futures sleeve** (e.g. iMGP DBi Managed Futures UCITS ETF, Xetra DBMF or EUR-hedged MFEH, TER about 0.75%). This outsources the diversified futures trend that is infeasible to run yourself at EUR 10K. | SG Trend 2010–25: CAGR 3.62% (2023 verified at −4.16%), Sharpe proxy about 0.3 (CI about −0.2 to +0.8 over 16 years), +27% in 2022, drawdown −21.8% to May 2025.<br>Hurst-Ooi-Pedersen 2010–16: net Sharpe 0.41.<br>Acts as crisis diversification. | About +0.0 to +0.1 Sharpe over D1, about 4–6%/yr. Better in grinding bear markets, a drag in years without trends. | About +0.1–0.15%/yr TER drag at portfolio level, plus 1–2 rebalancing trades a year. | As D1 | **Fund risk:** small, new fund, so closure, liquidity and hedging-cost risk.<br>**Droughts:** multi-year droughts (2011–13, 2016–18, 2023–25). |
| D3 | **Static risk-balanced UCITS core** (equity, EUR and US govt bonds, gold) scaled to about 5% vol, with annual or threshold rebalancing. This is the **benchmark and the fallback**. | Equity and term premia, not an anomaly.<br>60/40 Sharpe 0.59 (2004–20).<br>Risk parity at 10% vol target: Sharpe 0.89 but DD −31% (2004–20).<br>Vol targeting reduces tail risk (Harvey et al. 2018), but vol-managed alpha fails out of sample (Cederburg et al. 2020). | Sharpe 0.4–0.6, about 3.5–5%/yr.<br>Probably breaches 10% drawdown in a 2022-type year, when stocks and bonds fall together. | About 0.1%/yr plus TERs; 3–6 orders/yr. | IB execution, reporting | **Correlation regime:** a stock-bond correlation regime like 2022.<br>**Hurdle role:** it is the hurdle D1, D2 and D4 must clear net of costs before they justify their extra complexity. |
| D4 | **Drawdown-control overlay** (CPPI / Grossman-Zhou floor at about 0.9 × high-water mark) applied to D1 or D3, rebalanced monthly with bands. This is **a risk layer, not a source of return**. | Grossman-Zhou theory; the growth ceiling was verified in simulation.<br>R3 Monte Carlo at Sharpe 0.7: P(max DD <10%, 5y) rises from about 0.77 (static 6% vol, median CAGR 6.2%) to about 0.89–1.0 (k = 4 down to k = 1), at roughly equal or lower median return (5.4–6.4%/yr). This is gross of costs with daily, costless rebalancing (verify_R3). | Return is at most that of the underlying book.<br>Drawdown control is strong in theory, but with monthly rebalancing the drawdown can overshoot the floor between rebalances. | Not modelled. Comparable to ETF rotation at 0.5–1 switch/month, about 0.5–1%/yr (F2 lines). Weekly trims would cost 2.2–3.3%/yr at EUR 10K, which is not viable. | Equity snapshots and the existing realized-DD circuit breaker / pause logic map directly onto a floor rule; IB execution | **Cash lock:** after a drawdown, exposure is cut and recovery is slow.<br>**Whipsaw:** whipsaw near the floor.<br>**Gaps:** gap risk with monthly cadence.<br>**Return:** cannot raise return. |

### Leads that must **not** become directions (yet)
- **Daily contrarian timing of the composite** (verdict row 11). It comes from a post-hoc decomposition, nothing survives BH, and it has never been tested net of costs.
- **US 5-minute reversal** (row 12). It sits about 4× below break-even and vanishes with a one-bar delay.
- **US 1h R45-long at 10 days: +2.08% net.** The gain is concentrated in RGTI, QBTS, IONQ, SMCI and CLSK. That is universe selection and high beta, not skill.
- **Futures 10d cross-sectional IC of +0.100.** The sign flips under a different thinning. VX-FUT is priced on spot VIX, which distorts the futures-long tests.
- **Friday-close winners kept running** (+1.6–1.8% excess at +5 sessions). The sample is 6 weekends and about 6 symbol paths, so treat it as indicative only.

### Considered and rejected (evidence)
| Approach | Why rejected |
|---|---|
| The current family: intraday/4h multi-indicator technical score | This recon. Also Marshall-Cahan-Cahan 2008: 0 of 7,846 intraday rules survive data-snooping control, even before costs. Bajgrowicz-Scaillet 2012: winning rules cannot be picked in advance, and low costs erase them. |
| DIY diversified micro-futures trend | Granularity: no diversified book fits about 6% vol at EUR 10K. |
| Dual momentum / GEM | All-in on one asset, DD about 20–22%. Since 2010 it has trailed a passive index by 4.8 points a year. |
| Daily mean reversion (RSI(2), IBS) on UCITS ETFs | Costs of about 2–10%/yr including the flat state. UCITS S&P ETFs do not trade at the US close. Single-stock RSI(2) returned −0.7% CAGR net. |
| Calendar effects | Turn-of-month insignificant 2001–20; the pre-FOMC drift has been gone since 2015. |
| Overnight anomaly | Costs make it prohibitive; the NightShares ETFs were liquidated. |
| Carry | Not implementable at EUR 10K. |
| Factor UCITS ETFs | About market Sharpe, with equity-like drawdowns. Smart-beta alpha goes from +2.77% before launch to −0.44% after. |
| Long-only single-stock momentum | 0–0.2 Sharpe above the market. Retail point-in-time tests give t ≈ 0.25–1.8. Equity-like drawdowns. |
| Crypto technical-analysis bots | No edge in the sources. Spot crypto exists at IBIE, but German eligibility is unverified and its drawdowns are incompatible with the 10% limit. |

---

## 7. Technical items to fix (three tiers)

### Tier 1: blocks any restart, even on paper
1. **Purge the phantom queues.**
   - Clear `data/state/ipc_queue/pending.json`: it holds 306 phantom notifications that would reach Telegram about 10 s after the daemon starts.
   - Clear `close_ib.json` and `close_paper.json`.
   - Fix test isolation once: add an autouse fixture that redirects the module-level StateStores (`notification_queue._NQ_STORE`, `close_queue._STORE`) and the log handlers attached at import time. Make the TTL guards fail closed. (T1-testleak, confirmed ×2)
2. **Decide what to do with the 19 open paper positions.** They are 7 EU names from the 05-26 scan, hold 85–99% of CON, HYB and SMT equity, and are 5 months stale. Reset or reconcile them before any restart.
3. **Re-enable the local hooks.** Run `git config --unset-all core.hooksPath`: all 12 hooks are silently off, and pre-commit refuses to install while the setting exists. (confirmed)
4. **Fix CI.**
   - Pin ruff via the ruff-action `version:` input, and pin pyright.
   - Add a constraints or lock file: pandas 3.1.0 caused the 19 pyright errors.
   - Freeze time in `test_rates_not_stale` and move the rates-freshness alarm to runtime. (confirmed ×2)

### Tier 2: needed for the new research
5. **Validation layer.**
   - Nested selection in both standard and staged modes.
   - CSCV/PBO and DSR with an effective N.
   - Daily annualised Sharpe against a EUR UCITS benchmark, with trade timestamps.
   - Whole-grid reporting and pre-registration.
   - Effort M. It is net-negative only if dead code goes with it (`_staged_fold_worker`, the walk_forward config). (R2/B1 verifiers)
6. **Data.**
   - Point-in-time daily snapshots: Yahoo's `auto_adjust` rescaled 133 of 341 daily series between May and October.
   - Survivorship-aware EU/UCITS data, plus documented index proxies for the history before each UCITS launch.
   - Use Yahoo for live data only.
7. **FX and accounting correctness.**
   - Replace the static registry FX with point-in-time FX: 91 trades in NOK/SEK/EUR were booked as USD; the rates are 6–14% stale; IB commission fields came out about 10× too high for NOK and about 100× too low for GBp.
   - Persist partial-exit legs. About +1.7K gross is missing from `trades`, unvalidated.
   - IB_LIVE snapshots record zero fees.
   - CARVER's fee accumulator still carries the PR #51 double count (about $251).
   - MTN is mapped to Vail Resorts.
   - 10Y-FUT duplicates ZN.
   - .AX and .T orders are routed to the US commission schedule.
   - The paper model has no UK SDRT.
   - ExitReason values carry the enum prefix.
   - MAE/MFE of 0 is stored as NULL.
   - Unexplained 7267.T cash debits produce permanent equity steps.
8. **Python environment.** Force-reinstall the 29 cp311-only distributions in the py3.12 env, including fastrlock, kiwisolver and contourpy. sklearn, matplotlib and cupy are currently broken.
9. **Move off OneDrive.** Move the repo and DB: dehydrated `.git` objects cause mmap failures, there are 22 conflict copies, and a second Windows profile syncs the same folder.
10. **Correct docs and memory.**
    - CLAUDE.md "no spot crypto at IBIE" has been outdated since 2026-03-31.
    - "EU RT ~1.02%" is the paper model's own output.
    - The MEMORY.md/ROADMAP CPCV figures are not reproducible.
    - The v3.141.0 "145 losers" rationale is wrong.

### Tier 3: conditional; moot if intraday trading is dropped
11. **Intraday data issues.**
    - The forming bar and the 4h cache TTL freeze.
    - The Yahoo EU 4h stub bar lowers ATR by about 22%.
    - 5m history covers only 60 sessions.
    - The EU feed lags about 15 minutes.
12. **IBC is retired.** Installed: 3.23.0 with TWS 1037; TWS ≥ 10.48 needs 3.24.2. At a monthly cadence, use the built-in TWS/Gateway auto-restart with a weekly login, or Gateway in Docker. Make `ibc_command` degrade gracefully.
13. **Host uptime.** Modern Standby, lid close, Windows Update reboots and the missing autostart only matter if the strategy runs unattended or intraday.
14. **ib_async.** Pin `>=2.1.0,<3`, and avoid the client-ID fallback while IB bracket orders are resting (#240).
15. **decisions table.** It adds 3.65M SKIP rows a month with NULL structured fields. Logging only on state change cuts rows by about 18–27× (file about 3.4× smaller). Drop the 2 dead indexes (48 MB). The DB grows about 2 GB/month.

---

## 8. Open questions only the owner can answer
1. **Drawdown or return?** If they conflict, which wins: max DD below 10%, or return? On the evidence, DD under 10% means about 4–6%/yr expected. 15%/yr means accepting median drawdowns of about 15–25%, and still needs a Sharpe of 1 or more.
2. **What does "beat SPY risk-adjusted" mean?** Which metric (Sharpe, Sortino or Calmar), which window, and which EUR benchmark: an S&P 500 UCITS such as SXR8, MSCI World, or a 60/40? On Sharpe against SPY 2010–26, nothing is likely to win. On Calmar over a full cycle, several candidates do.
3. **What must paper trading prove, and how long should it run?** It cannot prove an edge within a few years. It can show implementation fidelity against a pre-registered backtest: fills, costs, tracking error. How many months? And which kill criteria should be written down in advance: max DD, months underwater, tracking gap?
4. **IBIE account setup.** EUR base currency? Fixed or Tiered pricing? The IB paper account ran on Fixed; Tiered needs SmartRouted API orders. Is holding USD for any US positions acceptable?
5. **Taxes.** Accumulating or distributing UCITS (Vorabpauschale)? A Freistellungsauftrag at IBIE? A Steuerberater check before going live?
6. **Standalone or satellite?** Is the EUR 10K standalone risk capital, or a satellite of a larger portfolio? The answer changes how strict the smooth-curve requirement needs to be.
7. **How hands-on?** Is semi-manual monthly execution acceptable (the bot proposes, the owner confirms on Telegram)? Or must it run unattended? If unattended, the host, IBC and uptime items move to Tier 1.
8. **Managed futures?** Is he open to a 10–20% UCITS managed-futures sleeve, given it is a small, new fund with a TER of about 0.75%?
9. **Crypto.** Consider IBIE spot crypto, after checking eligibility for a German resident, or keep it excluded?
10. **Data budget.** Is he willing to pay for survivorship-aware EU/UCITS research data (roughly EUR 20–60/month; prices unverified), or should we use free index proxies only?
11. **What stays?** Keep the 5-portfolio structure, the paper engine, Telegram and the dashboard? Is it OK to archive the scanner/score code? That would also satisfy the PR net-negative rule.
12. **Where did the CPCV figures come from?** "MAX 0.301 / SMART 0.253 / HYBRID 0.241 / CON 0.087 / CARVER 0.053" matches no file on disk.

---

## 9. Data-quality notes: they change $ figures, not verdicts
- **FX-corrected ledger:** gross −3,426, fees about 4,075–4,097, net −7,522. As booked: −3,904 / 4,229 / −8,133.
- **Equity snapshots vs the ledger.** Snapshot equity totals −7,271, against −8,133 in the ledger. Three things differ:
  - Partial-exit legs are missing from the ledger: about +1,736 gross estimated, 141 of 157 legs unvalidated.
  - 7267.T caused permanent equity steps: CARVER −703, HYBRID −430 and −127.
  - One full close is missing: CARVER UNH, +13.25.
- **`signals.price`** is the live tick only when the 1m fetch succeeded. Otherwise it is the bar close: 18.7–33.6% of rows (weekends, futures overnight).
- **Other:**
  - `snapshots.vix` is NULL on every row.
  - IB_LIVE fees are 0.
  - "MTN" is Vail Resorts.
  - BMA is the NYSE ADR.
  - signal_quality is EXCELLENT on 98% of trades, so it carries no contrast.
  - ROG.SW was scored for about 3 weeks on a frame frozen at 2026-03-16 (Yahoo feed dead), with 0 trades. [unverified as a claim; corroborated by the S1 fidelity verifier]

---

## 10. Provenance and guardrail
- **Numbers and sources.** Every number above traces to an agent note (`notes/<ID>.md`, with its scripts under `work/<ID>/`) and to its verifier notes (`notes/verify_*.md`, `notes/CC_*.md`) as summarised in the verified-claims JSON.
- **What SYN did not do.** SYN wrote no scripts, made no network calls, and touched the repo only for the final read-only status check below.
- **Not covered by this recon:**
  - live 5m behaviour inside the trade window (no data);
  - sub-hour horizons for the 4h/1h book;
  - exact live P&L of v3.141.0 (never ran);
  - a re-backtest of any proposed direction.
- **Tag key.** Tags map to the verified-claims JSON. `X#n` is the n-th claim of agent X, counted 1-based in JSON order; the verifier notes are `notes/verify_<X>_*.md`.

  | Agent | Claim numbers |
  |---|---|
  | B1 | #1 ROBUST label · #2 EU cost tier ("B1-cost") · #3 calendar exits · #4 exit/fill model · #5 universe split · #6 US 1h vs 5m · #7 forming-bar divergence · #8 branch / Tier-2 |
  | T1 | #1 4h score frozen · #2 uptime · #3 test leak ("T1-testleak") · #4 Yahoo data · #5 CI red · #6 cp311 env · #7 hooksPath · #8 decisions / DB / OneDrive |
  | R1 | #1 EU fees = paper model · #2 IBKR schedule / Carver cap · #3–#8 citation claims |
  | R2 | #1 validation layer · #2 US 5m never validated · #3 IBC · #4 ib_async · #5 frameworks · #6 data vendors · #7 intraday TA literature · #8 GitHub |
  | R3 | #1 max-DD MC ("R3-maxdd") · #2 paper can't prove edge ("R3-track") · #3 fees 73%/yr · #4 futures granularity · #5 cost table · #6–#8 citation claims (checked in `notes/CC_R3_evidence.md`, "CC_R3") |
  | F1 | #1 slices ("F1-slices") · #2 pooled gross · #3 where the money went · #4 calendar exits · #5 drawdowns ("F1-equity") · #6 paper vs IB · #7 CARVER "best" ("F1-best") · #8 data quality |
  | F2 | #1 turnover / fee drag · #2 no gross edge and IBIE repricing ("F2-break-even", "F2-di") · #3 micro futures · #4 turnover cap · #5 estimator bias · #6 accounting / code · #7 IBIE schedule · #8 taxes / market data |
  | F3 | #1 primary IC · #2 gate vs costs ("F3-gate") · #3 filters ("F3-filters") · #4 threshold ("F3-threshold") · #5 contrarian · #6 code limits · #7 10d artifact / sanity · #8 COMMISSION_HIGH [unverified] |
  | F4 | #1 exit replay ("F4-replay") · #2 holds / timing ("F4-timing") · #3 v3.141.0 breakeven ("F4-be145") · #4 stops vs noise · #5 Friday / EOD · #6 losers' MFE · #7 signal-aware trailing code [unverified] |
  | S1 | #1 pooled IC ("S1-stats" = its statistics verifier) · #2 R45 net of cost ("S1-netcost") · #3 fidelity ("S1-fidelity") · #4 longs = drift · #5 stability · #6 components ("S1-components") · #7 gate selectivity ("S1-gate") · #8 US stocks ("S1-US") |
  | S2 | #1 entries 38/551 · #2 row agreement · #3 frame identification · #4 late bars · #5 revisions ("S2 revisions verifier") · #6 performance of the 38 · #7 ROG.SW [unverified] · #8 code facts |
- **Guardrail.** `git -C "<repo>" status --porcelain` returned empty output (exit 0) at 2026-10-22T22:05Z. The repo is clean.
