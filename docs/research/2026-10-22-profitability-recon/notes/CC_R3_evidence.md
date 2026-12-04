# CC_R3_evidence - citation check of R3_evidence research claims (0-2)

Agent: CC_R3_evidence. Started 2026-10-22 (~21:20). Method: Exa web_fetch_exa / WebFetch on the URLs listed in
notes/R3_evidence.md sections 2.1-2.11 and 5. Timebox ~30 min. Status: COMPLETE (all cited sources reachable; verdict table at end). Advisor review not obtained (rate-limited).
Verdict scale: supported / partially_supported / unsupported / unreachable.

## Per-source log (appended as checked)

### Claim 0 sources (all 6 reachable via Exa web_fetch_exa, 2026-10-22)
- Marshall, Cahan & Cahan 2008 (ideas.repec, JEF 15(2):199-210): abstract VERBATIM "none of the 7846 popular technical trading rules
  we test are profitable after data snooping bias is taken into account. There is no evidence that the market is inefficient over this
  time horizon." The details "5-minute SPDR data" and "even before costs" are NOT in the abstract (checking full text / citing source next).
- Bajgrowicz & Scaillet 2012 (ideas.repec, JFE 106(3):473-491): abstract supports all three parts verbatim: daily DJIA 1897-2011; "an investor
  would never have been able to select ex ante the future best-performing rules"; "even in-sample, the performance is completely offset by
  the introduction of low transaction costs". SUPPORTED.
- Park & Irwin 2007 (doi, J Econ Surveys): abstract says modern studies show TA "consistently generate economic profits in a variety of
  speculative markets AT LEAST UNTIL the early 1990s"; 56 positive / 20 negative / 19 mixed of 95 modern studies; most studies subject to
  data snooping, ex-post rule selection, risk/cost estimation problems. Claim's "profits concentrated before the early 1990s" is a slight
  strengthening of "at least until" (abstract does not say profits stopped), and the claim omits that 56/95 studies were positive. Data-snooping
  part SUPPORTED. -> mild framing/cherry-pick flag.
- Chague, De-Losso, Giovannetti 2020 (SSRN 3423101): "97% of all individuals who persisted for more than 300 days lost money" (Brazilian
  equity futures market, day traders who began 2013-2015). SUPPORTED.
- Barber, Lee, Liu, Odean 2014 (JFM 18; doi resolves, eScholarship text): "less than 1% of the total population of day traders is able to
  predictably and reliably earn positive abnormal returns net of fees" (Taiwan 1992-2006). SUPPORTED.
- ESMA press release 27/03/2018: "NCAs' analyses on CFD trading across different EU jurisdictions shows that 74-89% of retail accounts typically
  lose money". SUPPORTED (note: pre-2018-intervention data; leverage-driven retail CFD losses, not algorithmic TA rules).
- Marshall et al. full text (repec.udesa.edu.ar PDF mirror, via Exa search highlights; ScienceDirect abstract page also lists it): 5-minute SPDR
  transaction data, 2002-01-01..2003-12-31; 7846 rules from FIVE SINGLE-INDICATOR families (filter, MA, support/resistance, channel breakout,
  OBV); "This is made without consideration of transaction and market impact costs. Once these are taken into account, the performance of
  these rules would be even worse." -> "5-minute SPDR" and "even before costs" SUPPORTED.
  Scope caveat: ONE instrument (SPY ETF), 2 years, single-indicator rules — not multi-indicator composites over ~420 multi-asset symbols on 5m-4h.

### Claim 1 sources (Exa web_fetch_exa, 2026-10-22)
- Petit 2026 SSRN 7427878 (EDHEC *student* working paper, posted 14 Sep 2026, not peer-reviewed): abstract VERBATIM "GEM has underperformed a
  passive index by 4.8 points a year since 2010, and its deepest drawdown in fifty-five years occurred in 2021-2023, while it was holding its
  defensive asset." SUPPORTED. Flags: (a) single non-peer-reviewed student paper; (b) "since 2010" includes 2010-2013, i.e. BEFORE GEM's
  publication (Antonacci book 2014) -> it is not strictly "post-publication decay"; (c) same abstract: full-sample 1971-2026 GEM 15.18% vs 11.27%
  CAGR, Sharpe 0.83 vs 0.50 (R3 cites this elsewhere, fine).
- Han, Han & Tian 2025, FRL 71 (Jan 2025, ScienceDirect S1544612324014909): highlights "The TOM effect is no longer significant after year 2001";
  abstract "disappears entirely after 2001"; subperiod 2001-01-02..2020-12-31, S&P 500. SUPPORTED (US large-cap only).
- Kurov, Wolfe & Gilbert, FRL 40 (online 2020-09-30; PMC7525326): "the pre-FOMC drift essentially disappeared after 2015" (sample to Dec-2019).
  SUPPORTED. Flag: post-2015 evidence = 2016-2019 only (~32 meetings); nothing after 2019 checked.
- Huang, Song & Xiang, "The Smart Beta Mirage", JFQA 59(6) Sep-2024 pp. 2515-2546 (online 11 May 2023): abstract says market-adjusted return
  "drops from about 3% 'on paper' before ETF listings to about -0.50% to -1% after". The exact +2.77 / -0.44 / -0.87 figures are NOT in the
  abstract (checking full text next). Direction and magnitude SUPPORTED.
- Hou, Xue & Zhang (RFS; doi hhy131): abstract VERBATIM 65% of 452 fail |t|>=1.96 with microcaps mitigated (NYSE breakpoints + VW), 82% at 2.78.
  SUPPORTED. Context flag: failure rate is conditional on VW/NYSE-breakpoint method; counter-view Jensen-Kelly-Pedersen 2023 (in R3 notes 2.10)
  is not mentioned in the claim text.
- McLean & Pontiff 2016 JF 71(1) (doi jofi.12365): abstract VERBATIM "Portfolio returns are 26% lower out-of-sample and 58% lower
  post-publication" (97 predictors). SUPPORTED.
- NightShares (etf.com 2023-07-20 + SEC 497 supplement 2023-07-14): liquidation SUPPORTED (Board 2023-07-14, last trading 2023-07-31,
  liquidation ~2023-08-10). The figures "-6.9% vs S&P +22%" are NOT in either cited source. etf.com: "NSPY is down 3%, while NIWM is down 6%
  during the past year, versus about a 15% gain for the S&P 500". Official N-CSR annual report (SEC, found by search, not cited by R3):
  NSPY since inception 2022-06-28 to 2023-05-31 NAV -7.20% vs S&P 500 +11.15%; ETF Stream (2023-08-10): NSPY -4.6% since launch vs S&P
  "double digits"; InvestmentNews: 2023 YTD NSPY -1.7% vs S&P +19.9%. => qualitative point SUPPORTED, numbers UNSUPPORTED/garbled
  (S&P +22% overstated vs any cited window). Also: ~13-month life = anecdote; CEO blamed timing, "operating costs weren't a factor".
- Hurst, Ooi & Pedersen 2017 JPM 44(1) (AQR pdf; Exhibit 1 is an image -> rendered page 4 to PNG with
  work/CC_R3_evidence/scripts/pdf_page_png.py and read it): Full sample 1880-2016: gross 18.0%, net of cost 11.0%, net of 2/20 7.3%,
  vol 9.7%, Sharpe net of fees and costs 0.76; 2000-09 Sharpe 0.61; 2010-16: 7.6% / 6.2% / 3.3%, vol 8.1%, Sharpe 0.41. SUPPORTED exactly.
  Caveat: hypothetical simulated returns with estimated costs (paper says costs "estimated with a significant amount of uncertainty").
- SG Trend inputs of work/R3_evidence/sg_trend_stats.py vs cited sources:
  * 2010-2019 (studylib SG Trend monthly report, Jul-2021 edition): 13.13, -7.93, -3.52, 2.67, 19.70, 0.04, -6.14, 2.20, -8.11, 9.23 -> MATCH exactly.
  * 2020 Hedgeweek 2021-01-07: "SG Trend Index ... finished the year up 6.24 per cent" -> MATCH (the SG table's 2020 row parses ~6.6/6.3, immaterial).
  * 2021/2022 PriceActionLab 2023-02-18 (blog): SG CTA Trend 2021 9.1%, 2022 27.4% -> 2021 MATCH; 2022 script uses 27.3 (immaterial).
  * 2024 AFI 2025-01-02 (URL slug says 2025 but article is about 2024): "up 1.4% with a day of December remaining, putting it up 2.6% for the
    year" -> script 2.50 OK (preliminary estimate, secondary).
  * 2023: placeholder -4.2 (unverified) — checking. 2025: +2.39 attributed in script docstring to "TTU Dec-2025 report", which is NOT among the
    cited URLs; cited sgmarkets May-2025 deck is about dispersion (first 6k chars show no -9.3% YTD figure) — checking.
  * sgmarkets May-2025 CTA update (PDF; text extracted with work/CC_R3_evidence/scripts/pdf_text.py): "The SG Trend Index suffered a loss of
    -4.9% in April, leaving it down -9.3% YTD" -> SUPPORTED.
  * 2023 (placeholder -4.2): now SOURCED by search (not cited by R3): TTU Dec-2023 report "SG Trend Index ... YTD loss of -4.16%";
    Return Stacked (Quantica) -4.1%; AI for Alpha -4%. Placeholder essentially correct.
  * 2025 +2.39: TTU Dec-2025 report "the SG Trend Index at +2.39 percent" (full year) -> correct, but this URL is not in R3's source list.
  * Recompute (work/CC_R3_evidence/scripts/sg_trend_recheck.py; `python -I sg_trend_recheck.py`, stdout sg_trend_recheck_stdout.txt):
    2010-2025 CAGR 3.62%, Sharpe proxy 0.29, 95% CI [-0.21, 0.79]. => "CAGR 3.6-4.2%" should read ~3.6%: the 4.2% upper bound came from
    DROPPING 2023 (a 15-year CAGR), not from a plausible 2023 value. Sharpe/CI SUPPORTED.
  * Extra context found (Bentley Reid Q4-2025 note, search result): "-21.8% drawdown in the SG Trend index to its May 2025 low was its 3rd
    deepest drawdown since 1999" -> relevant to "trend following survives with modest numbers" and to claim 2's MF sleeve.
- Smart Beta Mirage full text (Cambridge PDF + PolyU repository, via Exa search highlights): "CAPM alpha of 2.77% (t = 4.59) per year over an
  average 13-year period before ETF listings ... negative CAPM alpha of -0.44% per year over an average 6-year post-listing period";
  Panel B: ETFs "negative CAPM alpha of -0.59% (t = 1.69) per year before fees and -0.87% (t = 2.40) per year after fees". SUPPORTED exactly.
  Context: US domestic equity smart-beta ETFs listed 2000-2018; mechanism = data-mined/backtested index construction (pre-launch = backtest),
  i.e. backtest-vs-live decay rather than academic-publication decay. Citation year: online 2023, issue JFQA 59(6) 2024.

### Claim 2 sources
- Faber, "A Quantitative Approach to Tactical Asset Allocation Revisited 10 Years Later", JPM 44(2):156-167 (allocatortraining.com PDF;
  exhibits are images -> rendered pages 6-8 with scripts/pdf_page_png.py, PNGs in work/CC_R3_evidence/faber2017_p6/p7/p8.png):
  * Exhibit 4, 2006-2016 US stocks vs timing: return 7.66% vs 8.53%, vol 14.67% vs 9.38%, Sharpe 0.45 vs 0.80, MaxDD -50.95% vs -16.73%.
    -> "Sharpe 0.80 vs 0.45, maxDD -16.7% vs -51%" SUPPORTED exactly.
  * Text: "it went on to underperform stocks six of the next eight years" (after 2008-09); Exhibit 5 shows timing lagged 2009, 2010, 2011,
    2012, 2015, 2016 and TIED (identical) in 2013 and 2014. -> "lagged stocks in 6 of 8 years after 2009" SUPPORTED (wording: "after 2008",
    i.e. 2009-2016; R3's "after 2009" is slightly off but the 6/8 count matches the source).
  * Method caveats in the source: "Taxes, commissions, and slippage were excluded"; monthly data; trades at month-end close.
  * NOT cited by the claim but more on-point for a MULTI-ASSET long/flat recommendation: Exhibit 8 QTAA (5 assets, 10m SMA, T-bills when
    flat) out-of-sample 2006-2016: return 4.88%, vol 6.55%, Sharpe 0.59, MaxDD -9.45% (vs GAA buy&hold 3.51%, 12.81%, 0.19, -46.00%);
    in-sample 1972-2005: 11.73%, 6.84%, 0.81, -9.54%. This is CONSISTENT with claim 2's estimate (Sharpe 0.35-0.6, ~4-5.5%/yr, DD < 10%)
    and slightly stronger than the US-stocks numbers the claim quotes; note it is gross of costs/taxes and its OOS window contains 2008.
- Hoffstein / Newfound 2019-01-14 blog: "the former [9-month] returned just 43.1% over the period while the latter [10-month] returned 146.1%"
  (GEM, ~2008-2018 backtest, hypothetical, gross of fees except ETF ERs); recommends diversifying across lookbacks. SUPPORTED (blog [B]).
- Leong 2026-08-05 Medium blog [B] (pre-registered one-shot OOS 2014-01..2026-06): S&P 500 gross index CAGR 13.9%, MaxDD -23.9%, Sharpe 0.84
  (monthly excess over French RF, annualised); GEM honest 7.5% / -21.8% / 0.50. -> "SPY about 0.84 in 2014-26" SUPPORTED, but it is a
  single-author blog, and the claim's window label "2010-2026 SPY" does not match the 2014-26 figure it quotes. Calmar note from the same
  numbers: S&P 2014-26 Calmar ~ 13.9/23.9 = 0.58, inside the range implied by claim 2's own estimate (4-5.5% / 7-9% = 0.44-0.79) -> the
  "beats SPY on Calmar" part holds only over windows containing a deep equity crash ("full cycles"), not assured for 2014-26-type windows.
- Internal consistency of claim 2's "median 5-year maxDD about 7-9%" (work/R3_evidence/mc_maxdd_results.csv, t4, 5y, read-only):
  median maxDD @vol 6%: 9.4% (SR 0.3), 8.5% (SR 0.5), 7.8% (SR 0.7); @vol 4%: 5.8 / 5.3 / 4.9%. For the claim's own SR 0.35-0.6 at 5-6% vol
  => ~6.6-9.2% -> CONSISTENT. ("P(<10%) 0.6-0.77" in R3 sec. 5 uses SR 0.7 for its upper end, above the claim's own SR range; at 6% vol and
  SR 0.3-0.6 it is ~0.56-0.72.) iid MC; R3 itself notes autocorrelated trend droughts make real DD worse.
- "Each 1%/yr of cost removes about 0.17 Sharpe at 6% vol": 0.01/0.06 = 0.167 -> correct arithmetic.
- Park & Irwin full text not reachable (paywalled; only abstract via doi/Wiley/RePEc): the "concentrated before the early 1990s" nuance
  rests on the abstract's "at least until the early 1990s".

## Verdicts
| claim | verdict | key reasons |
|---|---|---|
| 0 TA family weakest; Marshall / B&S / Park-Irwin / base rates; live gross loss "is what this literature predicts" | supported (with framing flags) | All 6 sources exist; every attributed fact verified (Marshall's "5-min SPDR" + "before costs" confirmed in full text, not abstract). Flags: (i) evidence is indirect: Marshall = 1 ETF, 2002-03, single-indicator rule families; B&S = daily DJIA; base rates = discretionary retail day traders and leveraged CFD clients (ESMA 2018, pre-intervention), not systematic multi-indicator composites; (ii) Park & Irwin abstract says profitable "at least until the early 1990s" with 56/95 modern studies positive — claim strengthens to "concentrated before" and omits the positive majority (and R3's own Hsu-Taylor-Wang 2016 FX counterpoint); (iii) "weakest of all families" is R3's judgement (6b/7 rows are equally negative after costs); (iv) the literature predicts ~zero GROSS edge, not a gross loss: "consistent with" is defensible, "what it predicts" overreaches; -3,904 = -8,133 + 4,229 from CLAUDE.md post-mortem (arithmetic OK), and paper "gross" may still embed simulated slippage. |
| 1 post-publication decay + trend-following modest numbers | partially_supported | Exact: Petit (non-peer-reviewed EDHEC student paper) 4.8 pts/yr since 2010 + deepest DD 2021-23; Han-Han-Tian TOM insignificant 2001-2020; Kurov et al. pre-FOMC drift gone after 2015 (data to 2019); Smart Beta Mirage 2.77 / -0.44 / -0.87 (full text); HXZ 65%/82% of 452; McLean-Pontiff 58%; HOP 0.76 (1880-2016) / 0.41 (2010-16) from Exhibit 1. WRONG/UNSUPPORTED: NightShares "-6.9% vs S&P +22%" appears in neither cited source (etf.com: NSPY -3% 1-yr vs S&P ~+15%; official N-CSR: -7.20% vs +11.15% since 2022-06-28 to 2023-05-31) — liquidation itself confirmed. OVERSTATED: SG Trend 2010-25 CAGR "3.6-4.2%": 2023 is now sourced at -4.16% (TTU) -> CAGR 3.62%; the 4.2% bound came from dropping 2023. Sharpe proxy 0.29, CI [-0.21, 0.79] reproduced. Framing: GEM "since 2010" includes 2010-13 pre-publication; smart-beta decline is backtest-vs-live data mining; JKP 2023 counter-view to HXZ omitted; NightShares' 13-month life is an anecdote. |
| 2 monthly multi-asset long/flat trend on UCITS ETFs as best fit | supported (as a labelled synthesis) | Faber JPM 2017 Exhibit 4: 2006-16 timing Sharpe 0.80 vs 0.45, maxDD -16.73% vs -50.95% exact; "underperform stocks six of the next eight years" (2009-16; 2013-14 tied). Hoffstein 2019: 9m vs 10m GEM 43.1% vs 146.1% exact. SPY 0.84 (2014-01..2026-06) from Leong Medium blog [B]; label "2010-2026 SPY" mismatches the 2014-26 figure. Estimates consistent with R3 MC (median 5y maxDD 6.6-9.2% for SR 0.35-0.6 at 5-6% vol) and with the more relevant, uncited Faber Exhibit 8 QTAA OOS 2006-16: 4.88%/yr, vol 6.55%, Sharpe 0.59, maxDD -9.45% (gross of costs/taxes; monthly). Caveats: Faber excludes costs/taxes; Calmar win vs S&P only over windows with a deep crash (2014-26 S&P Calmar ~0.58 sits inside the estimate's 0.44-0.79); iid MC understates trend droughts; SG Trend had a -21.8% DD to May-2025 (relevant to the optional MF sleeve). |

## Close-out
- Repo check: `git -C "<repo>" status --porcelain` returned EMPTY (repo untouched).
- Downloads isolated in work/CC_R3_evidence/dl_aqr, dl_sg, dl_faber; extraction scripts in work/CC_R3_evidence/scripts (run with -I).
- Not done: Park & Irwin full text (paywalled); no other new research beyond the 2023/2025 SG Trend values and NightShares figures needed to check the claims.
