# CC_R1_reddit - citation check of R1_reddit research claims (0-5)

Agent: CC_R1_reddit. Started 2026-10-22. Method: Exa web_fetch_exa (mirrors) + WebFetch. Status: COMPLETE (all cited sources reachable; verdict table at end).
Verdict scale: supported / partially_supported / unsupported / unreachable.

## Per-claim log (appended as checked)

All cited URLs were reachable via Exa web_fetch_exa (reddit content via reddlx / sentinel-team / enmlounge mirrors). Fetched 2026-10-22.
Extra (not in the claims' source lists, opened only to check attributions): the7circles.uk systematic-trading-5-speed +
leveraged-trading-2 (S53), sentinel 1ug70gp (S24), 1vdgzm6 (S30), 1vuwi1g (S25), 1qvozlf (S37), dev.to botgauntlet (S4), dev.to isazajuancarlos (S50).

### Claim 0 (TA / confluence / regime-filter signals: no gross edge, negative after costs) - PARTIALLY SUPPORTED
- S39 reddlx (score 191, u/tanweer919, "12 days ago" on crawl): all quoted numbers verbatim-correct (1,441 stocks / ~2.4M signals / no |t|>2.3;
  231 instruments none beat random; SMC 4H 477 stocks 2023-26 same win rate as random, 3.8-16.5 bp/trade worse; RSI(2) SPY +16.9% vs +214.9%).
- S42 1vm342g ("Backtested my crypto strategy properly, got zero edge", posted ~2026-08-09): "zero gross edge. Coin flip before fees, negative after"
  - verbatim; 10 coins, 3y, ~6,000 trades, self-reported.
- S31 1vr2n5d (~2026-06-17): PF 1.05 -> 1.54 -> 1.05 after open/close timestamp fix; 6/48 vs ~12 - verbatim. BUT a reply disputes "~12 expected"
  (adjacent buckets share trades, effective expectation ~1-2, so 6 = no evidence either way, not "below random"); and the OP's baseline MR edge is
  "clearly real, just not big enough per trade to cover costs" (gross edge exists; the regime filter adds nothing).
- S23 1vpfgjp (title is "Is TA algo trading real?", ~2026-06-15): OP found zero profitable TA strategies (self-report, no numbers); several replies claim
  TA works for them (unverified).
- S7 scienmag (Gaona et al. 2026, data 2022-2023): 5/40 positive avg return/trade after costs (6/40 positive cumulative), 0/10 FX - verbatim. BUT the
  source also says the profitable ML strategies "consistently outperformed random trading" = gross predictive signal exists; failure is after costs.
- Overreach: "no gross directional edge" is contradicted in part by three cited sources: S39's own survivor (SPY/QQQ buy-the-dip in uptrends = a
  TA + trend-filter rule with an edge over random entries, 84% of it overnight), S7 (signal beats random, dies at fees), S31 baseline (tiny real gross
  edge). Supported narrower reading: intraday/4H pattern & indicator signals on single names/crypto are ~zero gross and negative net of costs.
  "Every composite analogue failed" holds (S42, S31; S28 counter-example is 86 days with hedged losers).

### Claim 1 (turnover vs cost decides; slowing down is the fix) - SUPPORTED (with flags)
- S39 ML ranking 13.2 / 11.0 / 7.7 / 2.4 %/yr at 0/2/5/10 bp per side - verbatim. S39(e) SPY 10:30->close ~-3.9%/yr vs SPY ~+22%/yr 2023-26 - verbatim.
- S35 1vz08cn: "Overtrading was my #1 alpha drain", 82% forced rotations, 6.7-day holds, ~1,267 trades/3y; min hold 3->20 days + 2.5x score gain
  won in bear/recovery/AI-bull - verbatim. Caveats: backtest harness on daily candles, "some tiers use a simulated AI-accuracy ceiling"; commenters
  call it AI-generated; posted 56 days before 2026-08-26 = ~2026-07-01 (R1 says ~2026-08).
- S22 1ux3vn3 (~2026-04-09): "15m pipeline fully disabled ... consistently negative after realistic costs (~25 bps round-trip drag)" - verbatim.
  The "improvement" is a 4h/1d walk-forward backtest + prop challenge, no live P&L; author is exploring signal sales.
- S14 qoppac 2020/04: speed limit "do not spend more than one third of your expected pre-cost returns on costs" - verbatim.
  MISATTRIBUTION: "day-trading is out" is NOT in this post; it is Mike Rawson's line in the7circles.uk summary of Carver's book Systematic Trading (S53).
- "Practitioners ... improved": backtest-level evidence only (S35, S22); no live before/after record.

### Claim 2 (backtest / CPCV / WF weak predictors; look-ahead passes WF) - SUPPORTED in substance, evidence text has errors
- S17 quantpedia (Wiecki et al. 888 algos): Sharpe R^2 < 0.025; more backtests -> bigger IS-OOS gap - verbatim. (Same paper: non-linear ML on
  backtest features reaches R^2 = 0.17, so backtests are not information-free.)
- S33 1uw38by (~2026-04-08): best IS +62.6% -> OOS -8.9%; median -8.7% is the median of all 324 combos (not an OOS median; claim's parenthetical is
  ambiguous). Omitted: a priori-reasoned settings held up +50.2% IS -> +16.3% OOS.
- S40 1vw2rxx (~2026-06-27): MISQUOTE. Body: one experiment, best of 200 zero-edge strategies; conventional Sharpe test calls THAT winner "99.5%
  significant"; DSR gives 43.7% and rejects. Not "accepts 99.5% of the best of 200" (the post title's "approved 99.5% of them" conflicts with its body).
- S18 openquant runbook (synthetic data): "spread of CPCV paths is not a confidence interval" and DSR power 20% at true SR 0.74 - verbatim. Omitted:
  CPCV and walk-forward "both remove the selection bias ... within about 0.1 of the true Sharpe"; CPCV mean s.d. ~0.31 across datasets on controls.
  => supports "noisy / low power" (so OOS SR 0.05-0.30 = weak evidence either way), not "biased"; no cited source compares CPCV/WF to live results.
- S34 1v5gcwc (posted ~2026-05-01, R1 says ~2026-07): "Same trades, different P&L? It's costs ... Different trades? ... lookahead-contaminated";
  "one field pulling latest-value instead of point-in-time. Every fold poisoned, walk-forward passed anyway" - verbatim (one-comment anecdote).
- Conflation: "S31, S30, S34: HTF values merged on bar open or unclosed bars created whole edges that passed walk-forward". S30 (1vdgzm6) is a
  "slight" look-ahead ("figures plausible, just slightly optimistic"), no walk-forward mentioned; S31 passed a 3-year holdout + split-half/quarter
  (not literally WF); only S34 mentions WF, and its bug was a point-in-time field, not a HTF merge.

### Claim 3 (survivors are modest, SPY-like, lag in bull runs; none 15-25%/yr with <15% DD) - SUPPORTED (hedged appropriately)
- S39: dip-buy 804 trades since 1993, ~70% win, ~+0.25%/trade, 6-9%/yr alone; month-end 202 trades since 2002, ~+0.86%/trade; 50% SPY + 50%
  residual momentum 18.1% vs 13.8% incl. delisted, 1999-2019 7.9% vs 6.3% with -59% vs -55% MaxDD; t 1.8 - verbatim. Caveats: author's edit says
  the delisted run covers Jan-2014..mid-2026 (claim says 2015-26) and the 20.7->18.1 drop is not all survivorship; the blend's 2015-26 MaxDD is not
  reported; this survivor is +4.3 pts/yr over SPY with worse 1999-2019 DD, so "SPY-like with lower DD" fits S20/S21 better than the blend.
- S20 fasttrack: 9.2% vs 10.8%, MaxDD -33.7% vs -55.2%, 2010-Sep 2026 8.1% vs 14.1% - verbatim; "excluding costs and taxes" (gross).
- S21 simplestocktrade (2026-10-15): 10.57% vs 11.04%, Sharpe 0.85 vs 0.63, 2010-2019 4.89% vs 13.26% - verbatim; 69 trades, 0.5c/share.
- S19 Keystone: "no in-scope signal reliably beats a 60/40 on a risk-adjusted, net-of-cost, out-of-sample basis" (~20 pre-registered) - verbatim.
- S6 dev.to turtle: -57.7%, 75.6% MaxDD, 26 Exness markets Jan-2020..Sep-2026 - verbatim (swap/commission partly zero).
- Nearest counter-examples in R1's own log, not mentioned: S24 (crypto XSMOM 20 coins: net Sharpe 2.26, MaxDD -12.4% on a ~1.8-y test slice of
  2020-25, CAGR not given; a replication says it dies 2024+, DSR ~0.93; long/short perps) and S22 (4h/1d crypto WF backtest Sharpe 1.87/4.50, $
  DD with no capital base). Neither shows a verifiable multi-year % return with <15% DD net of costs, so the "none shows" statement stands.

### Claim 4 (IBKR Ireland spot crypto since 2026-03-31; PRIIPs routes; elective pro) - SUPPORTED (one evidence line misread)
- IBKR IE press release 2026-03-31: launch for "eligible individual investors in the EEA" via IBIE, 11 coins (list matches), commissions
  0.12%-0.18%, zerohash integration, "Product availability may vary based on country of residence" - verbatim.
- IBKR IE crypto page: 17 coins listed, USD 1.75 min per order capped at 1% of value, custody at zerohash europe B.V. (AFM CASP 41000042),
  not ICS-protected; "All rates as of September 30, 2026" (the date stamps the rate comparison). CLAUDE.md "Max crypto: 0 (EU IB: no spot crypto
  trading)" confirmed in project instructions -> outdated since 2026-03-31.
- financialexpertclass (reviewed 2026-08-24): PRIIPs KID block on US ETFs; elective professional 2 of 3 (EUR 500k incl. cash; avg 10 significant
  trades/quarter over 4 quarters; >=1 y finance-sector role); US single stocks not blocked; IBKR's own PRIIPs pages list UCITS equivalent, CFD on the
  US ETF, or professional status. It calls the options-exercise route "unconfirmed" and does NOT recommend it.
- Bogleheads t=471199 (2026-05-05): OP quotes an IBKR Campus answer (non-KID ETF assignment = cash-settled, no shares); a reply calls that rep
  misinformation; a Dutch user reports buying VT by selling puts at IBKR. => "IBKR statement vs user reports", not "conflicting IBKR answers".
- S41 1tpmn05 MISREAD (likely): text says options on US products "did work as EU citizen", but the next sentences ("No problem i thought, then i just
  switch to the EU Products ... the only broker who could handle it was Tastytrade to circumvent the UCITS ban") only make sense with a missing
  "not". Treat S41 as ambiguous/contrary, not as support for the options route. Options-on-US-ETFs support rests on one Bogleheads anecdote.
- Crypto TA no edge: S4 (pre-cost sign undetermined after day-cluster bootstrap; "no evidence of an edge"), S50 (best t = 0.16 net), S23 (self-report).
- CME micros as a legal route is not covered by the cited pages (consistent with the brief, not evidenced here).

### Claim 5 (paper != live; same-code diff log; small effective N; escape paths) - PARTIALLY SUPPORTED
- S16 IBKR Campus (2025-08-26): "Fills are simulated from the top of the book"; "Stops ... are always simulated ... may result in slightly different
  behavior" - verbatim. IBKR frames the differences as slight and says price/margin are "modeled realistically"; "not a faithful proxy" is R1's
  stronger inference (practitioner opinion in S32 thread backs it).
- S3 1v56b7h: polled stops make paper lie (his sim was MORE pessimistic: 66% gap vs near-trigger live fill); ~1,500 trades per arm for a 5-pt
  win-rate edge - verbatim.
- S4: "number of independent events was in the tens, even though the table showed thousands of rows" - verbatim; thread conclusion "this history
  can rule out a large edge, but it cannot confirm or reject a small one" also supports. Note same-day correction: the 81%/19% cost/signal split
  is "not statistically supportable".
- S32 1vmdce4 (u/veskald): same code for backtest and live + side-by-side execution log - verbatim. But the same thread credits other fixes as much
  or more (u/backtest_ai: calibrated probabilistic fill model "did more for a backtest matching live than any other single engine change"; broker
  view as only truth; go live at tiny size) -> "THE practice credited" overstates a single practice.
- S34 quote verified (see claim 2). S41: ~2 years, 200-250k NLOC (OP); "the strategy is like 10% of the work" is a reply, not the OP.
- S1 enmlounge MISSTATEMENT: $8k (Apr-2024) -> ATH $546k (mid-Sep-2024) -> $18k in Jan-2025 when he TURNED IT OFF; $7k/$3k (Feb/Mar-2025) are
  "how it would have continued". Also the poster says live matched the backtest closely, so S1 is regime/alpha-decay + leverage, not a paper/live gap.
- "Those who escaped ... anchored on buy-and-hold with a small systematic satellite": sources show 50/50 (S39 main portfolio, S21 blend), not "small";
  the escape narratives are self-reported, mostly backtests or switch-offs (S39 runs a forward paper record; S50/S26 switched off). Opinion presented
  as a finding.

## Verdict table (rule: verdict follows the claim's headline; evidence-text errors go in the note)
| # | Verdict | Main reason |
|---|---------|-------------|
| 0 | partially_supported | Numbers verbatim, but "no gross directional edge" contradicted in part by cited S39 (dip-buy survivor), S7 (beats random gross), S31 baseline; S28 is a (weak) composite that did not fail |
| 1 | supported | All numbers verbatim; "day-trading is out" is from the7circles book summary (S53), not the qoppac URL; "improved" is backtest-level only |
| 2 | partially_supported | S17/S18/S33/S34 verified, but no source compares CPCV/WF to live (S18: unbiased, low power); S40 misquoted; S30/S31 do not show WF-passing whole edges |
| 3 | supported | All figures verbatim; hedged as absence of evidence; S24/S22 near-misses do not meet the bar |
| 4 | supported | Crypto launch verbatim in IBKR IE press release + product page; S41 likely misread; options route "unconfirmed" per financialexpertclass |
| 5 | partially_supported | S16/S3/S4/S32/S34 verified; S1 misstated ($18k at switch-off, $3k hypothetical); "small satellite" vs 50/50 in sources; single "the practice" overstated |

Repo guardrail: git -C "<repo>" status --porcelain -> empty (0 lines), exit 0, run at end of this check. Nothing in the repo was read or modified by this agent.
