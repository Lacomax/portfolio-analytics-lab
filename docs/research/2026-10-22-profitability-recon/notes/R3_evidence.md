# R3_evidence — Evidence table of strategy families for a EUR 10K IBIE account

Status: COMPLETE (pending final review). Limitations: no long-history price data was available (data/ohlcv/ absent),
so no family was re-backtested here; numbers are from sources (tagged) or from the MC/cost scripts in work/R3_evidence/.
Agent: R3_evidence. Date: 2026-10-22. Scope: research (external sources) + small reproducible computations
(Monte Carlo max-DD vs vol/Sharpe; cost model at EUR 10K). Scripts: work/R3_evidence/.
Note: shared OHLCV prep data (data/ohlcv/, notes/01_ohlcv_manifest.md) did NOT exist at start (20:50); no Yahoo used.

## 0. Method
- Sources: peer-reviewed papers first, practitioner papers (AQR, Man, CFM) second, live indices / ETF track records third, blogs only as decay anecdotes (flagged).
- "Net Sharpe" = after realistic costs for the family as published; where the paper is gross, the haircut is stated.
- Fit test vs success definition: (a) out-of-sample/replicated; (b) implementable at EUR 10K IBIE; (c) low turnover; (d) max DD < 10% after vol targeting; (e) beat SPY risk-adjusted.

## 1. Evidence table
Legend — "net Sharpe (realistic)" = my estimate for a retail, post-publication, after-cost implementation at EUR 10K
(not the paper's gross number, which is quoted in the sources column). DD = peak-to-trough. Fit = smooth curve /
max DD < 10% after vol targeting / beat SPY risk-adjusted. Cost %/yr from section 4 (cost_model.py).

| # | Family | Evidence quality (OOS / replication / live) | Published Sharpe | Net Sharpe realistic @EUR10K | Typical max DD | Turnover | Min capital / IBIE instruments | Cost @EUR10K | Decay evidence | Fit |
|---|---|---|---|---|---|---|---|---|---|---|
| 1 | Time-series momentum / diversified trend (futures, CTA) | Strong long-history backtests (1880–2016, 67 mkts); 35+ yrs live CTA indices; BUT asset-level predictability statistically weak (Huang et al. 2020) | MOP 2012 diversified >1 gross; HOP 2017: 0.76 net of 2/20 (1880–2016), 0.41 net in 2010–16 | 0.2–0.4 via a UCITS managed-futures ETF (live 2010–25 SG Trend proxy ~0.3, 95% CI ≈ -0.2..+0.8 with n=16 years; HOP long history 0.76 net is the optimistic anchor); futures DIY not feasible | multi-year droughts (2011–13, 2016–18, 2023–25); intra-year DD not measured here | Low–mod (weeks–months) | Futures: >= ~EUR 100–250K for diversification (sec. 4B). At 10K: iMGP DBi Managed Futures UCITS ETF (Xetra DBMF USD / MFEH EUR-hedged, TER ~0.75%) | ~0.75% TER + spread | 2010s weak (SG Trend 2010–19 CAGR 1.75%), 2022 +27%, 2023–25 ~flat; 2010–25 CAGR 3.6–4.2% | Diversifier, crisis alpha; NOT smooth alone; did not beat SPY RA since 2010 |
| 2 | Long-only absolute momentum / 10-month SMA on multi-asset ETFs (Faber GTAA) | Published 2006/07; out-of-sample 2006–2016 reported by author; simple, few parameters but specification-fragile | Timing on US stocks 2006–16: Sharpe 0.80 vs 0.45, maxDD -16.7% vs -51% | 0.4–0.6 | 10–17% (monthly data understates) | ~1–2 RT/asset/yr | EUR 10K OK: 5–8 UCITS ETFs + money-market ETF (XEON) | 0.5–0.7%/yr | Return edge vs equities gone post-2009 (lagged stocks 6 of 8 yrs); DD reduction persisted | BEST FIT for smooth curve; DD<10% needs vol ~5–6% |
| 3 | Dual momentum / GEM (Antonacci) | Pre-pub backtest strong; post-pub (2014–2026) clearly worse; fragile to lookback | 1971–2026: Sharpe 0.83 vs 0.50 (Petit 2026) | 0.3–0.5 | ~20–22% (2021–23 deepest in 55 yrs) | ~1.5 switches/yr | EUR 10K trivial (2–3 UCITS ETFs) | ~0.1–0.3%/yr | Underperformed passive by 4.8 pts/yr since 2010 (Petit 2026); OOS 2014–26 Sharpe 0.50 vs S&P 0.84 (Leong 2026, blog) | Fails DD<10% (all-in single asset); fails beat-SPY post-2010 |
| 4 | Cross-sectional momentum (stocks / sectors / countries) | Very well replicated for stocks (JT 1993; AMP 2013); crash-prone; ETF-level evidence weak | Long-short stocks ~0.5 raw, ~1.0 risk-managed (Barroso-Santa-Clara 2015) — gross, long-short | 0–0.2 above market for long-only retail; long-short not implementable | Long-short crashes -50% to -80% (1932, 2009); long-only = equity DD 35–55% | High for stocks; mod for ETF rotation | Stocks: 20–50 names x EUR 200–500 → min-commission drag; ETFs: momentum factor UCITS ETFs | Stocks 2–6%/yr; ETF rotation 0.9–2.1%/yr | Country/sector ETF momentum insignificant 1997–2014 (NAJEF 2015); smart-beta mirage | No (equity-like DD) |
| 5 | Volatility targeting / risk parity | Vol targeting: robust across 60+ assets since 1926 for tail/DD reduction; Sharpe gain only for equity/credit; vol-managed "alpha" fails OOS (Cederburg et al. 2020) | US equities 0.40 → 0.48–0.51 (Harvey et al. 2018); S&P Risk Parity 10%TV 2004–20: 0.89, maxDD -31% | +0.05–0.1 on equity; risk parity 0.3–0.6 in a positive stock-bond correlation regime | Risk parity -25% (8% TV) to -31% (10% TV) 2004–20; up to ~-30% in 2022 | Monthly with bands (weekly trims cost 2–3%/yr at 10K) | UCITS: 90/60 WisdomTree US Efficient Core (Xetra WTEF, TER 0.20%, AUM only ~USD 23M) | 0.1–0.7%/yr if monthly | 2022 broke stock-bond hedge | Essential TOOL to hit DD target, not an alpha source |
| 6a | Short-term reversal: canonical RSI(2) on index ETF | Index autocorrelation negative since 2000s in 20 indices (Baltussen et al. 2019) — real, small; published retail rules heavily overfit; decay suggestive, not significant | MAC(5) reversal Sharpe 0.63–0.67 after 1999 (gross, index level, not the RSI rule) | <= 0.3; risk-adjusted worse than simply holding ~10% SPY (blog) | ~15% at 10% time-in-market (no stops) | ~7 RT/yr | UCITS S&P ETFs don't trade at the US close; MES = 3.2x account notional; Eurex FSXE (EUR ~6K) is the only granular index future | ~1.1–1.2%/yr | SPY per-trade gross 0.83% → 0.55% post-2008, p=0.066 (blog); best-of-60 grid: deflated Sharpe < 0.001, holdout excess Sharpe -0.92 (blog audit) | No: execution timing (UCITS), overfitting, dominated by a static small allocation |
| 6b | Short-term reversal: IBS-style daily rules / single-stock RSI(2) | As 6a; stock-level reversal profits largely consumed by costs | — | <= 0 after costs | single-stock RSI(2) 2015–26: -57% (blog) | Very high (~50+ RT/yr) | as 6a | ~8–9%/yr on UCITS ETFs | single-stock RSI(2) net 10 bp/side CAGR -0.7% (blog) | No (cost-infeasible at 10K) |
| 7 | Overnight vs intraday anomaly | Documented 1993–2006+ (Cooper-Cliff-Gulen 2008; Lou-Polk-Skouras 2019) | Large gross, before costs | < 0 after costs at retail | n/a | ~250 RT/yr | Needs US close/open execution; not via UCITS | Prohibitive | NightShares 500 ETF: -6.9% vs S&P +22%, liquidated Aug-2023 | No |
| 8 | Calendar: turn-of-month, pre-FOMC, Halloween | TOM strong 1926–2005 (McConnell-Xu 2008) | TOM days 0.15%/day vs ~0 otherwise (1926–2005) | ~0 net | small (in market ~20% of days) | 12 RT/yr full size | UCITS S&P / MSCI World ETF | ~2%/yr | TOM insignificant 2001–2020 (Han, Han & Tian 2025); pre-FOMC drift gone after 2015 (Kurov et al. 2021) | No |
| 9 | Carry (FX / futures) | Strong, multi-asset (Koijen et al. 2018); crash risk in FX carry | 0.78 avg per asset class; 1.2 diversified (gross) | n/a at 10K | FX carry crashes (2008) | Low–mod | Spot FX disabled (IDEALPRO min); micro FX futures only 0/1 contract | n/a | — | No at 10K (only indirectly via MF ETF) |
| 10 | Factor investing via UCITS ETFs | Replication crisis: 65% of 452 anomalies fail (HXZ 2020); -58% post-publication (McLean-Pontiff 2016); counter-view JKP 2023 | Smart-beta indices +2.77%/yr CAPM alpha pre-launch → -0.44% post-launch (-0.87% ETF after fees) | ≈ market Sharpe ± 0.1 | Equity-like 30–55% | Low | UCITS factor ETFs (MSCI World Momentum/Quality/Value/Min-Vol), TER 0.25–0.30% | ~0.1%/yr + TER | Value 2007–2020 drawdown; smart-beta mirage | No as standalone; min-vol tilt only marginal |
| 11 | Technical analysis rule sets, incl. intraday multi-indicator composites (Tradebot's family) | Weakest: STW 1999, Bajgrowicz-Scaillet 2012 (no persistence, costs kill), Marshall et al. 2008 (0 of 7,846 intraday rules after snooping, BEFORE costs); FX daily rules time-varying (Hsu-Taylor-Wang 2016) | — | <= 0 (best estimate) | — | Very high | — | Tradebot live: fees 8.5% of capital in 6 weeks | Park-Irwin 2007: profits concentrated pre-1990 | No |
| 12 | Benchmark: buy-and-hold diversified (e.g. 60/40 global) + vol target | Not an anomaly; equity/term premia | 60/40: 0.59 (2004–20, S&P DJI) | 0.4–0.6 | 60/40: -36% (2004–20); -20% in 2022 | ~0 | EUR 10K trivial | ~0.1%/yr | — | Baseline every candidate must beat net of costs |

## 2. Family notes (sources, decay, implementation at IBIE)
Source tags: [V] = verified this session from the source/abstract; [M] = from memory of a canonical paper, not re-fetched;
[B] = blog / practitioner, lower weight; [S] = secondary report of an index number.

### 2.1 Time-series momentum / trend following
- [V] Moskowitz, Ooi, Pedersen (2012) "Time series momentum", JFE 104(2):228–250 — significant TSMOM in each of 58 liquid
  futures; diversified portfolio earns substantial abnormal returns, best in extreme markets (Sharpe > 1 gross, from memory
  of the tables). https://doi.org/10.1016/j.jfineco.2011.11.003
- [V] Hurst, Ooi, Pedersen (2017) "A Century of Evidence on Trend-Following Investing", JPM 44(1) — 67 markets, 1880–2016,
  1/3/12m TSMOM: excess 11.0% net of costs, 7.3% net of 2/20, vol 9.7%, Sharpe 0.76 net; positive every decade;
  2000–09 Sharpe 0.61, 2010–16 0.41 (net). https://www.aqr.com/-/media/AQR/Documents/Insights/Journal-Article/AQR-JPM-Fall-2017.pdf ;
  https://papers.ssrn.com/sol3/papers.cfm?abstract_id=2993026
- [V] Huang, Li, Wang, Zhou (2020) "Time series momentum: Is it there?", JFE 135(3):774–794 — 47 of 55 assets t<1.65;
  only 3 significant OOS R2; pooled t=4.34 < bootstrap critical values (12.53 / 4.83); TSM performs like a strategy
  that just buys assets with positive historical mean (no predictability needed). https://doi.org/10.1016/j.jfineco.2019.08.004
  Also cites Kim, Tse, Wald (2016, JFM): TSMOM profits driven by vol scaling; unscaled ≈ buy-and-hold.
- [V/S] Live: SG Trend Index (10 largest trend CTAs, net of fees) 2010..2019 = +13.1, -7.9, -3.5, +2.7, +19.7, 0.0, -6.1,
  +2.2, -8.1, +9.2 (SG report table https://studylib.net/doc/25849493/sg-trend-monthly-report); 2020 +6.2
  (https://www.hedgeweek.com/ctas-rise-best-monthly-gain-five-years-managed-futures-hedge-funds-end-2020/); 2021 +9.1 [B];
  2022 +27.3 (AQR / Hedgeweek); 2023 NOT verified (SG CTA Index ~-3%); 2024 +2.4–2.6 [S]
  (https://alternativefundinsight.com/lynx-and-transtrend-gain-as-ctas-end-2025-on-a-high/); 2025 ≈ +2.4 [S], after -9.3% YTD
  in April 2025 (https://content.sgmarkets.com/CTA_UPDATE_KEEPING_UP_WITH_THE_TRENDFOLLOWERS_2025). Constituent dispersion ~15 pts/yr.
  Computed (work/R3_evidence/sg_trend_stats.py; `python -I sg_trend_stats.py`): 2010–2025 CAGR 3.6–4.2% (range = with/without
  the unverified 2023 value), annual-return SD ~10%, Sharpe proxy 0.29–0.34 with SE ≈ 1/sqrt(16) = 0.25 → 95% CI ≈ -0.2..+0.8;
  2010–2019 CAGR 1.75%, Sharpe proxy 0.16. 2026 YTD: not found.
- Implementation at IBIE: diversified futures impossible at EUR 10K (sec. 4B). UCITS route: iMGP DBi Managed Futures
  Fund R USD UCITS ETF (ISIN LU2951555585, Xetra DBMF) / EUR-hedged class (LU3359622902, Xetra MFEH), TER 0.75% on most
  listings (0.85% on one) — replicates CTA index returns; UCITS track record short (US DBMF since 2019: 2021 +11.5%,
  2022 +21.6% [B]). https://www.finanzfluss.de/informer/etf/lu3359622902/ . Alternative: DIY long/flat trend on 5–8 UCITS ETFs.

### 2.2 Long-only absolute momentum (Faber GTAA)
- [V] Faber (2007, JWM; 2013 update SSRN 962461) — 10-month SMA, monthly; 5-asset GTAA timing: DD 46% → < 10% in-sample
  1973–2005; OOS 2006–2012 beat B&H by >2 pts/yr with lower DD. https://mebfaber.com/wp-content/uploads/2016/05/SSRN-id962461.pdf
- [V] "Revisited 10 years later" (Practical Applications/JPM): US stocks 2006–2016: timing 8.53% vs 7.66%, vol 9.4% vs 14.7%,
  Sharpe 0.80 vs 0.45, max monthly DD -16.7% vs -51.0%; lagged stocks in 6 of 8 years after 2009.
  https://allocatortraining.com/wp-content/uploads/2023/06/A-Quantitative-Approach-to-Tactical-Asset-Allocation.pdf
- [V] Hoffstein / Newfound (2019) specification risk: GEM with 9- vs 10-month lookback returned 43% vs 146% over the same
  period → diversify across lookbacks. https://blog.thinknewfound.com/2019/01/fragility-case-study-dual-momentum-gem/

### 2.3 Dual momentum (Antonacci GEM)
- [V] Antonacci (2018) extended backtest 1950–2018: GEM Sharpe 0.96 vs S&P 0.52, worst DD -17.8%.
  https://www.optimalmomentum.com/extended-backtest-of-global-equities-momentum/
- [V] Petit (2026) SSRN 7427878 replication 1971–2026: 15.18% vs 11.27% CAGR, Sharpe 0.83 vs 0.50, max DD 21.7% vs 50.9%,
  1.5 trades/yr; BUT "GEM has underperformed a passive index by 4.8 points a year since 2010, and its deepest drawdown in
  fifty-five years occurred in 2021–2023". https://papers.ssrn.com/sol3/papers.cfm?abstract_id=7427878
- [B] Leong (2026, pre-registered one-shot OOS 2014-01..2026-06, next-open fills, 25 bp/switch): GEM 7.5% CAGR, DD -21.8%,
  Sharpe 0.50 vs S&P 13.9%, -23.9%, 0.84. https://medium.com/gradient-growth/global-equities-momentum-beat-the-market-for-16-years-then-i-ran-the-honest-out-of-sample-test-7fb458fe9b3b
- [V] ReSolve (2019): original 12-month spec converged to the median of all specs out of sample.
  https://investresolve.com/inc/uploads/pdf/global-equity-momentum-a-craftsmans-perspective.pdf

### 2.4 Cross-sectional momentum, sector/country rotation
- [M] Jegadeesh & Titman (1993, JF); Asness, Moskowitz, Pedersen (2013, JF) value & momentum everywhere;
  Daniel & Moskowitz (2016, JFE) momentum crashes (1932, 2009); Barroso & Santa-Clara (2015, JFE) risk-managed momentum
  Sharpe ~0.53 → ~0.97.
- [V] Momentum with country and US sector ETFs (N. Am. J. Econ. & Finance 2015, S106294081500042X): cross-sectional
  momentum profits insignificant 1997/1999–2014; TSMOM worse than buy-and-hold except 2008.
  https://www.sciencedirect.com/science/article/abs/pii/S106294081500042X
- [V] Molchanov & Stangl (2023, IJFE) "The myth of business cycle sector rotation": at best 0.16%/month with perfect
  cycle foresight, gone after costs. https://onlinelibrary.wiley.com/doi/10.1002/ijfe.2882
- [V] Vanstone, Hahn, Earea (2020, Accounting & Finance): long-horizon (24/1/24) sector-ETF momentum significant —
  but chosen from a large grid. https://doi.org/10.1111/acfi.12724

### 2.5 Volatility targeting / risk parity
- [V] Harvey, Hoyle, Korgaonkar, Rattray, Sargaison, Van Hemert (2018) "The Impact of Volatility Targeting", JPM 45(1):14–33:
  Sharpe up only for equities/credit (US equities 1927–2017: 0.40 → 0.48–0.51), negligible for bonds/FX/commodities;
  lowers left tails and max DD for 60/40 and risk parity. https://people.duke.edu/~charvey/Research/Published_Papers/P135_The_impact_of.pdf
- [V] Cederburg, O'Doherty, Wang, Yan (2020, JFE) — 103 equity strategies: vol-managed portfolios do not systematically
  outperform; real-time versions earn lower Sharpe than unmanaged (structural instability).
  https://doi.org/10.1016/j.jfineco.2020.04.015 ; [M] Moreira & Muir (2017, JF) original in-sample alphas.
- [V] S&P Risk Parity Index (10% TV) Jan-2004–Jun-2020: 9.14%/yr, vol 10.3%, Sharpe 0.89, max DD -31.2%; 8% TV: -25.4%;
  60/40: Sharpe 0.59, DD -36.4%; March 2020 -10.7% in one month at 10% TV.
  https://www.spglobal.com/spdji/en/documents/research/research-indexing-risk-parity-strategies.pdf
- [V] 2022: basic risk-parity drawdown up to ~30% (LGIM, https://blog.landg.com/categories/investment-strategy/risk-parity--the-quant-favourite-struggled-through-2022/).
- [V] UCITS leverage-light core: WisdomTree US Efficient Core UCITS ETF (90% US equity + 60% UST futures), ISIN IE000KF370H3,
  Xetra WTEF (EUR), TER 0.20%, inception 2023-10, AUM USD 22.9M on 2026-10-20 (small → closure risk).
  https://www.wisdomtree.com/gb/products/equities/wisdomtree-us-efficient-core-ucits-etf---usd-acc

### 2.6 Short-term reversal / RSI(2) / IBS
- [V] Baltussen, van Bekkum, Da (2019) "Indexing and stock market serial dependence around the world", JFE 132(1):26–48 —
  index serial dependence positive until 1990s, negative since 2000s in 20 indexes; linked to indexing/ETF arbitrage;
  trading against MAC(5) after March 1999: Sharpe 0.63 (all indexes) / 0.67 (S&P 500), similar on futures/ETFs.
  https://doi.org/10.1016/j.jfineco.2018.07.016  → supports a real but small effect, gross of costs.
- [B] RSI(2) on SPY 1993–2026 (canonical rule): CAGR 4.46% vs 10.86% B&H, max DD -14.9%, time in market 10.5%; 0 of 144
  variants beat B&H CAGR; post-2008 gross/trade 0.83% → 0.55%, Sharpe 0.92 → 0.57 (p=0.066, not significant).
  https://research.creativebyzuniga.com/rsi2/ ; [B] best-of-60 RSI grid on SPY: deflated Sharpe < 0.001, holdout excess
  Sharpe -0.92 https://holdoutlabs.io/samples/reports/02-spy-rsi2 ; [B] single-stock RSI(2) S&P 1500 2015–2026 net 10 bp/side:
  CAGR -0.7%, max DD -57%. https://quant4free.com/analysis/rsi2-mean-reversion/ ; [B, vendor] Connors Research (2018) claims
  RSI-25 on SPY still worked 2009–17 (conflict of interest).
- [M] Stock-level short-term reversal profits are largely consumed by trading costs (Avramov, Chordia, Goyal 2006, JF).
- IBIE mechanics: UCITS S&P 500 ETFs trade in European hours only → close-to-close US signals cannot be executed;
  MES is 3.2x account notional; IB index CFDs give granularity but add financing (~benchmark + spread) — not evaluated.

### 2.7 Overnight vs intraday
- [M] Cooper, Cliff, Gulen (2008) "Return differences between trading and non-trading hours: like night and day" (not re-fetched);
  [V] Lou, Polk, Skouras (2019, JFE 134(1):192–213) — momentum and reversal premia earned entirely overnight, most other
  factors intraday; "transaction costs will make the actual profitability ... much less attractive".
  https://doi.org/10.1016/j.jfineco.2019.03.011
- [V] NightShares 500 (NSPY) / 2000 ETFs: launched 2022, liquidated Aug-2023; NSPY -6.9% total return vs S&P 500 +22% since
  inception. https://www.etf.com/sections/news/2-nightshares-etfs-close-after-struggling-gain-traction ;
  https://www.sec.gov/Archives/edgar/data/1199046/000158064223003676/nightshares497s.htm

### 2.8 Calendar effects
- [V] McConnell & Xu (2008) FAJ 64(2):49–64 — 1926–2005 CRSP VW: TOM (4 days) 0.15%/day vs -0.001% other days; 31 of 35
  countries. https://www.tandfonline.com/doi/abs/10.2469/faj.v64.n2.11
- [V] Han, Han, Tian (2025) "The disappearing turn-of-month effect", Finance Research Letters 71 — TOM insignificant in
  2001–2020 (S&P 500), linked to post-decimalization liquidity. https://www.sciencedirect.com/science/article/abs/pii/S1544612324014909
- [V] Chen & Chua (2011, J. Financial Planning): T-bill/TOM switching underperforms buy-and-hold in the ETF era.
  [V, counter] Liu (2013) TOM moved earlier (day -4..+2) in 2001–2011.
- [V] Kurov, Wolfe, Gilbert (2021) "The disappearing pre-FOMC announcement drift", FRL 40 — drift (Lucca-Moench 2015)
  essentially disappeared after 2015. https://pmc.ncbi.nlm.nih.gov/articles/PMC7525326/
- [M] Halloween / Sell-in-May (Bouman & Jacobsen 2002 AER) — persistent but mainly a lower-exposure, not higher-Sharpe, effect; not re-verified.

### 2.9 Carry
- [V] Koijen, Moskowitz, Pedersen, Vrugt (2018) "Carry", JFE 127(2):197–225 — carry Sharpe 0.78 average across 9 asset
  classes, 1.20 for the diversified global carry factor (gross); negative skew in FX/commodity carry; drawdowns coincide.
  https://research-api.cbs.dk/ws/portalfiles/portal/57294842/lasse_heje_pedersen_et_al_carry_acceptedmanuscript.pdf
- [M] Brunnermeier, Nagel, Pedersen (2008) carry crash risk. At EUR 10K: not implementable as long-short (sec. 4B).

### 2.10 Factor investing and the replication crisis
- [V] Hou, Xue, Zhang (2020) "Replicating anomalies", RFS 33(5):2019–2133 — 452 anomalies; 65% fail |t|>=1.96 (82% with
  t>=2.78) once microcaps are controlled (NYSE breakpoints, value weights); replicated ones much smaller than reported.
  https://doi.org/10.1093/rfs/hhy131
- [V] McLean & Pontiff (2016) JF 71(1):5–32 — 97 predictors; returns 26% lower out-of-sample and 58% lower post-publication.
  https://doi.org/10.1111/jofi.12365
- [M] Harvey, Liu, Zhu (2016) RFS — t > 3.0 hurdle (not re-fetched). Counter-view [V] Jensen, Kelly, Pedersen (2023, JF)
  "Is there a replication crisis in finance?" — majority of factors replicate, cluster into 13 themes, work out of sample
  in 93 countries (Bayesian). https://doi.org/10.1111/jofi.13249
- [V] Huang, Song, Xiang (2023) "The Smart Beta Mirage", JFQA — US smart-beta indexes: CAPM alpha +2.77%/yr (t=4.59)
  before ETF launch vs -0.44%/yr after; ETF returns -0.59% before fees, -0.87% after fees.
  https://www.cambridge.org/core/journals/journal-of-financial-and-quantitative-analysis/article/smart-beta-mirage/35CA1CEA091A485DDA960BB2D9930BC9

### 2.11 Technical analysis profitability (the family Tradebot belongs to)
- [V] Park & Irwin (2007) "What do we know about the profitability of technical analysis?", J. Econ. Surveys 21(4):786–826 —
  early studies: profitable in FX/futures, not stocks; 95 modern studies: 56 positive, 20 negative, 19 mixed, profits
  "at least until the early 1990s"; most studies suffer data snooping, ex-post rule selection, risk/cost estimation problems.
  https://doi.org/10.1111/j.1467-6419.2007.00519.x
- [V/M] Sullivan, Timmermann, White (1999) JF 54(5):1647–1691 — White's Reality Check over the expanded BLL universe on
  100 years of DJIA (abstract verified: https://doi.org/10.1111/0022-1082.00163); [M] the best rule is significant in-sample
  but not in the 1987–1996 out-of-sample decade.
- [V] Bajgrowicz & Scaillet (2012) JFE 106(3):473–491 — DJIA 1897–2011 with FDR: no persistence (investor could never select
  future winners ex ante) and "even in-sample, the performance is completely offset by the introduction of low transaction costs".
  https://ideas.repec.org/a/eee/jfinec/v106y2012i3p473-491.html
- [V] Marshall, Cahan, Cahan (2008) JEF 15(2):199–210 — 5-minute SPDR data 2002–2003; "none of the 7846 popular technical
  trading rules we test are profitable after data snooping bias is taken into account" — before transaction costs.
  https://ideas.repec.org/a/eee/empfin/v15y2008i2p199-210.html
- [V] Hsu, Taylor, Wang (2016) JIE 102:188–208 — FX, 30 currencies, 1971–2015, >21,000 rules, stepwise SPA: substantial
  predictability in some periods/currencies, time-varying (adaptive markets) — the strongest pro-TA result, but daily FX
  (not accessible at 10K: IDEALPRO minimum; bot's own NSGA-II forex OOS corr +0.002). https://doi.org/10.1016/j.jinteco.2016.03.012
- [M] Neely & Weller (2003, JIMF) intraday FX technical rules: no excess return after realistic costs (not re-verified).
- [M] Backtest overfitting: Bailey, Borwein, Lopez de Prado, Zhu (2014, Notices AMS); Bailey & Lopez de Prado (2014, JPM)
  Deflated Sharpe; Harvey & Liu (2015, JPM) "Backtesting".
- Base rates for short-horizon retail trading:
  [V] Chague, De-Losso, Giovannetti (2020) "Day trading for a living?" — Brazilian equity-futures day traders who persisted
  > 300 days: 97% lost money, 1.1% earned more than minimum wage. https://papers.ssrn.com/sol3/papers.cfm?abstract_id=3423101
  [V] Barber, Lee, Liu, Odean (2014, JFM 18) — Taiwan 1992–2006: "less than 1% of the day trader population is able to
  predictably and reliably earn positive abnormal returns net of fees". https://doi.org/10.1016/j.finmar.2013.05.006
  [V] ESMA (2018): "74-89% of retail accounts typically lose money" on CFDs; FR-AMF/IT-CONSOB: those who trade most lose most.
  https://www.esma.europa.eu/press-news/esma-news/esma-agrees-prohibit-binary-options-and-restrict-cfds-protect-retail-investors ;
  https://eur-lex.europa.eu/eli/dec/2018/796/oj/eng

## 3. Feasibility math: max DD < 10% vs vol target and Sharpe (Monte Carlo)
Script: work/R3_evidence/mc_maxdd.py ; cmd: `python -I mc_maxdd.py --paths 10000 --seed 7 --rf 0.02 --thr 0.10`
(output mc_maxdd_stdout.txt / mc_maxdd_results.csv; max binomial SE of any probability 0.005). Daily returns,
true net Sharpe S, vol target sigma, cash 2%/yr; three innovation models (Gaussian; Student-t df=4; t4 + monthly
vol-regime noise sd 0.30 = imperfect vol targeting). Results are nearly identical across the three models.

P(max drawdown < 10%) — Student-t(4) model (rows = true net Sharpe, cols = vol target):
| horizon | Sharpe | 4% | 6% | 8% | 10% | 12% |
|---|---|---|---|---|---|---|
| 3y | 0.5 | 0.98 | 0.81 | 0.53 | 0.27 | 0.12 |
| 3y | 0.7 | 0.99 | 0.87 | 0.61 | 0.35 | 0.17 |
| 5y | 0.0 (no edge) | 0.84 | 0.38 | 0.12 | 0.02 | 0.00 |
| 5y | 0.5 | 0.96 | 0.68 | 0.32 | 0.10 | 0.03 |
| 5y | 0.7 | 0.98 | 0.77 | 0.42 | 0.16 | 0.05 |
| 5y | 1.0 | 0.99 | 0.87 | 0.58 | 0.28 | 0.10 |
| 10y | 0.5 | 0.91 | 0.44 | 0.10 | 0.01 | 0.00 |
| 10y | 0.7 | 0.96 | 0.58 | 0.16 | 0.02 | 0.00 |
| 10y | 1.0 | 0.98 | 0.74 | 0.31 | 0.07 | 0.01 |
Median 5y max DD at Sharpe 0.7: 7.8% (vol 6%), 10.7% (vol 8%), 13.4% (vol 10%).

Owner's return target vs drawdown (work/R3_evidence/mc_targets.py; `python mc_targets.py`; t4, 10,000 paths/cell, seed 13):
| target total return | true Sharpe | implied vol | P(maxDD<10%, 5y) | median maxDD 5y | median maxDD 10y |
|---|---|---|---|---|---|
| 8% | 0.7 | 8.6% | 0.34 | 11.4% | 13.9% |
| 8% | 1.0 | 6.0% | 0.87 | 7.0% | 8.3% |
| 15% | 0.7 | 18.6% | 0.00 | 25.1% | 30.3% |
| 15% | 1.0 | 13.0% | 0.05 | 15.6% | 18.6% |
| 20% | 1.0 | 18.0% | 0.00 | 21.5% | 25.8% |
| 25% | 1.0 | 23.0% | 0.00 | 27.0% | 32.1% |

Reading: with a realistic evidence-based net Sharpe of 0.5–0.7, "max DD < 10%" forces a vol target of ~4–6%,
i.e. expected EXCESS return of ~2–4%/yr (+ cash ~2%) => ~4–6%/yr total. 15–25%/yr is incompatible with
max DD 10–15% unless true net Sharpe is well above 1.0, which no low-turnover retail-implementable family in the
literature delivers net of costs. Caveat: iid model; trend-following has positive skew/autocorrelated drawdowns —
real multi-year droughts (e.g. SG Trend 2011–2013, 2023–2025) make DD worse than iid at the same Sharpe.

### 3b. How long must paper trading run? (track_record.py — DONE)
Script: work/R3_evidence/track_record.py ; cmd: `python -I track_record.py --paths 20000 --seed 11`
(output: work/R3_evidence/track_record_stdout.txt, track_record_gate.csv). Daily sampling, iid; Lo (2002)/Mertens (2002)
SE of Sharpe; Bailey & Lopez de Prado (2012) MinTRL; Memmel (2003) test for difference of Sharpe ratios.

A1. Years of daily track record needed to reject "Sharpe <= 0" (one-sided 95%):
| true net Sharpe | years (normal) | years (exkurt 5, skew -0.5) | years (two-sided 95%) |
|---|---|---|---|
| 0.3 | 30.1 | 30.4 | 42.7 |
| 0.5 | 10.8 | 11.0 | 15.4 |
| 0.7 | 5.5 | 5.7 | 7.9 |
| 1.0 | 2.7 | 2.8 | 3.9 |
| 1.5 | 1.2 | 1.3 | 1.7 |

A2. Years needed to show Sharpe_strategy > Sharpe_SPY (SPY true Sharpe 0.5), one-sided 95%:
| true SR strat \ corr with SPY | 0.0 | 0.3 | 0.6 | 0.9 |
|---|---|---|---|---|
| 0.7 | 135 | 95 | 54 | 14 |
| 1.0 | 22 | 15 | 9 | 2.2 |
| 1.5 | 5.4 | 3.8 | 2.2 | 0.5 |

B. "Paper gate" = realised Sharpe > realised SPY Sharpe AND maxDD < 10% (strategy vol 6%, corr 0.3, rf 2%; 20,000 paths, SE <= 0.0035):
| true SR \ months | 6 | 12 | 24 | 36 |
|---|---|---|---|---|
| 0.0 (no edge) | 0.385 | 0.330 | 0.249 | 0.193 |
| 0.5 | 0.504 | 0.494 | 0.473 | 0.443 |
| 0.7 | 0.547 | 0.563 | 0.573 | 0.566 |
| 1.0 | 0.617 | 0.661 | 0.710 | 0.733 |
(at vol 8%: SR0 passes 0.303 @12m / 0.112 @36m; SR0.7 passes 0.542 @12m / 0.431 @36m)

Reading: a zero-edge strategy passes a 12-month paper gate ~1 time in 3; a genuinely good one (SR 0.7) only ~55%.
Likelihood ratio of a pass ~1.7 at 12m, ~3 at 36m. "Beat SPY risk-adjusted" cannot be statistically
confirmed by paper trading in any practical horizon unless true Sharpe >= ~1.5. The paper phase can only
falsify (detect a gross implementation/cost gap vs backtest), not prove edge; the edge must come from prior evidence
(replicated, out-of-sample literature) + a pre-registered backtest.

## 4. Cost model at EUR 10K (IBKR Ireland)
Script: work/R3_evidence/cost_model.py ; cmd: `python -I cost_model.py` (output cost_model_stdout.txt).
Verified inputs (IBKR Ireland site, fetched 2026-10-22):
- Germany/Xetra stocks & ETFs: Tiered 0.05% min EUR 1.25 max EUR 29 + exchange/clearing fees; Fixed (SmartRouting)
  0.05% min EUR 3.00 all-in. https://www.interactivebrokers.ie/en/pricing/commissions-stocks-europe.php
- US stocks: Tiered USD 0.0035/sh min 0.35; Fixed USD 0.005/sh min 1.00 (max 1% of value). Same page.
- Futures: CME micros (MES, MNQ, M2K, MYM, 2YY/5YY/10Y/30Y, MCL, MGC, SIL...) USD 0.25/contract + exchange/reg fees;
  E-micro FX and 1OZ gold USD 0.15 + fees; EUR-denominated futures EUR 0.65 + fees.
  https://www.interactivebrokers.ie/en/pricing/commissions-futures.php
- Cash interest: EUR balance 0–10,000 earns 0%; above 10,000 earns BM-0.5% (1.976% on 2026-09-18), and NAV < USD 100k
  gets a proportionally lower rate. => a EUR 10K account earns ~0 on idle cash; long/flat strategies must park cash
  in a money-market UCITS ETF (e.g. Xtrackers EUR Overnight Rate Swap, XEON) or short Bund ETF.
  https://www.interactivebrokers.ie/en/accounts/fees/pricing-interest-rates.php
Assumed (NOT verified): exchange/clearing EUR 0.70 per Xetra order (Tiered), CME exchange+NFA ~USD 0.37/side,
half-spreads 3–4 bp for major UCITS ETFs.

A. ETF strategies, cost per year as % of a EUR 10,000 account (Fixed / Tiered):
| strategy shape | orders/yr x size | cost %/yr |
|---|---|---|
| Buy & hold 3-ETF core, 1 rebalance/yr | 3 x 1,000 | 0.10 / 0.07 |
| Monthly trend filter, 6 sleeves, ~1.5 round trips/sleeve/yr | 18 x 1,667 | 0.66 / 0.47 |
| Monthly rotation top-3, 1 switch/month | 24 x 3,333 | 1.04 / 0.89 |
| Monthly rotation top-3, 2 switches/month | 48 x 3,333 | 2.08 / 1.78 |
| Weekly vol-target trims (2 x EUR 500/week) | 104 x 500 | 3.33 / 2.24 |
| Turn-of-month, full size, 12 RT/yr | 24 x 10,000 | 1.92 / 2.09 |
| RSI(2) canonical (~7 RT/yr; Connors 62 trades 2009–17, backtrex 73 trades/10y), full size | 14 x 10,000 | 1.12 / 1.22 |
| IBS-style daily rule (~50 RT/yr, assumed), full size | 100 x 10,000 | 8.00 / 8.70 |
=> At EUR 10K, minimum commissions make anything above ~1 switch/month or frequent vol-target trims cost
1–3%/yr, i.e. a third to all of a realistic excess return of 2–4%/yr. Vol targeting must use monthly
rebalancing with no-trade bands. High-turnover daily mean-reversion (IBS-style) on UCITS ETFs is cost-infeasible;
canonical RSI(2) is affordable (~1.1%/yr) but fails on other grounds (row 6a). UCITS S&P ETFs on Xetra/LSE do not
trade at the US close, so close-to-close US signals cannot be executed as published.

B. Micro futures granularity (prices = last bot-DB prices 2026-05-27, work/R3_evidence/last_fut_prices.txt via
last_fut_prices.py, read-only SQL `SELECT symbol, MAX(timestamp), price FROM signals WHERE symbol LIKE '%-FUT' ... GROUP BY symbol`;
vols are long-run assumptions):
| contract | notional EUR | 1 contract's vol as % of EUR 10K | capital for 1 contract = 10% vol budget |
|---|---|---|---|
| MES micro S&P 500 ($5) | 32,346 | 52% | 51,754 |
| MNQ micro Nasdaq ($2) | 51,649 | 114% | 113,627 |
| M2K micro Russell ($5) | 12,577 | 28% | 27,670 |
| MYM micro Dow ($0.5) | 21,704 | 33% | 32,557 |
| MGC micro gold (10 oz) | 38,614 | 62% | 61,782 |
| 1OZ gold (1 oz) | 3,861 | 6% | 6,178 |
| SIL micro silver (1,000 oz) | 66,057 | 185% | 184,961 |
| MCL micro WTI (100 bbl) | 7,891 | 28% | 27,620 |
| M6E micro EUR/USD | 12,499 | 9% | 8,750 |
| M6A micro AUD/USD | 6,143 | 6% | 6,143 |
| FSXE Eurex micro Euro Stoxx 50 (EUR 1/pt) | 6,068 | 11% | 10,923 |
| FDXS Eurex micro DAX (EUR 1/pt) | 25,185 | 45% | 45,333 |
| 10Y micro 10-yr yield (DV01 $10) | ~12k-equiv. | 8% | 7,724 |
Round-trip cost is tiny (0.003–0.04% of notional); the binding constraint is granularity: only 1OZ, M6A, M6E,
10Y-yield and FSXE are small enough, each still 6–11% account vol per single contract, so positions are
0-or-1 contract (no vol targeting possible). Carver's rule of thumb wants ~4x the last column. A diversified
futures trend system is NOT viable at EUR 10K; one MES contract = 3.2x account notional (consistent with the
post-mortem note that a 2% max-risk-at-stop would disable all non-MET futures; actual bot sizing not audited here).
Eurex micro specs: https://www.eurex.com/ex-en/markets/idx/stx/euro-stoxx-50-derivatives/products/Micro-EURO-STOXX-50-Index-Futures-2615510

## 5. Realistic expectations for best-fitting combinations
All numbers EUR, nominal, pre-tax, after trading costs and TERs; they are estimates built from sections 1–4,
not backtests of a specific rule set (no long-history price data was available to this agent).

| combination | instruments (IBIE, verify ISIN/ticker before use) | turnover / cost | expected net Sharpe | vol target | expected total return | max DD expectation | fits? |
|---|---|---|---|---|---|---|---|
| A. Multi-asset long/flat trend (10-month SMA or blended 3/6/12m TSMOM, lookback-diversified), monthly, portfolio vol target 5–6% with no-trade bands; idle sleeves in a money-market ETF | Global equity (e.g. iShares Core MSCI World EUNL / Core S&P 500 SXR8 / Core EM IMI IS3N), EUR govt bonds, US Treasuries (UCITS), gold ETC (Xetra-Gold 4GLD / IGLN), broad commodity UCITS swap ETF, XEON for cash | ~18–30 orders/yr → 0.5–0.7%/yr + TER ~0.2% | 0.35–0.6 (each 1%/yr of cost costs ~0.17 Sharpe at 6% vol) | 5–6% | ~4–5.5%/yr (excess 2–3.5% + cash ~2%) | median 5y maxDD ~7–9%; P(<10% over 5y) ≈ 0.6–0.77 (MC, sec. 3) | Best fit for "smooth + DD<10%"; beats SPY on Calmar over full cycles, unlikely on Sharpe vs the 2010–2026 SPY |
| B. A + 10–20% UCITS managed-futures sleeve (iMGP DBi, TER 0.75%) | as A + Xetra MFEH/DBMF | + ~0.1–0.15%/yr TER drag at portfolio level | +0.0–0.1 vs A (diversification in 2008/2022-type years; drag in 2023–25-type years) | 5–6% | ~4–6%/yr | similar to A, better in grinding bears | Same as A |
| C. Static risk-balanced core (equity / govt bonds / gold) scaled to ~5% vol, annual rebalance | 3 UCITS ETFs + XEON | ~0.1%/yr | 0.4–0.6 | 4–5% | ~3.5–5%/yr | ~10–15% in 2022-type (stock-bond both down) without a trend filter | Benchmark A must beat net of costs |
| D. Owner's 15–25%/yr goal | any | — | would need > 1.0 net | 13–25% | 15–25% | median 5y maxDD 16–27% even at true Sharpe 1.0 (mc_targets.py) | Not attainable with max DD 10–15% on current evidence |

"Beat SPY risk-adjusted" — needs a definition before paper trading: (i) metric (Sharpe vs Sortino vs Calmar/MAR);
(ii) window (SPY Sharpe ~0.4–0.5 since 1928, 0.65 in 1993–2026 [B, holdoutlabs], 0.84 in 2014–2026 [B, Leong]); (iii) currency —
SPY in USD vs S&P 500 in EUR unhedged (EUR/USD moves change vol and DD); a UCITS proxy (e.g. SXR8 in EUR, total return) is the
honest benchmark for an IBIE account. On Sharpe, no family above beat SPY out-of-sample in 2010–2026; on Calmar most
trend/absolute-momentum variants do over full cycles because SPY's max DD is 34–55%. Statistically confirming either
inside a paper phase is not possible (sec. 3b).
Tax flag (verify with a Steuerberater): German Abgeltungsteuer ~26.4% on realised gains each year; equity-fund
Teilfreistellung 30%; Vorabpauschale on accumulating funds. Higher turnover realises gains earlier (lost deferral) — favours low turnover.

## 6. What this means for Tradebot's current design
1. The current design (score -100..+100 from trend/momentum/volatility/volume/mean-reversion components on 5m/1h/4h bars,
   ~420 symbols, 5-minute scans) sits in family 11: the family with the weakest out-of-sample, after-cost evidence
   (Marshall et al. 2008: 0 of 7,846 intraday rules survive data-snooping control even before costs; Bajgrowicz-Scaillet 2012:
   no ex-ante selectable rules, low costs erase in-sample profits; retail base rates 97% / < 1% / 74–89% losers).
   The live result — gross P&L -3,904 USD before fees on 892 trades (-4.38 USD/trade) — is what this literature predicts.
   (Trade-level diagnosis belongs to other agents.)
2. Cost arithmetic (from CLAUDE.md post-mortem numbers): fees 4,229 USD = 8.5% of the 5 x 10K = 50K capital in the 42-day
   window (2026-04-15..05-27) → ~73%/yr annualised drag (`python -c "print(4229/50000*365/42)"`), 4.74 USD/trade. No family in
   section 1 earns gross returns of that order; the best-fitting families earn ~2–4%/yr excess.
3. The Feb-2026 CPCV "ROBUST" verdicts (OOS Sharpe 0.05–0.30) were statistically uninformative: a true Sharpe of 0.3 needs
   ~30 years of daily data to reject zero (sec. 3b), and NSGA-II over 20 parameters adds multiple-testing haircuts
   (Deflated Sharpe). Live losses do not contradict the CPCV numbers — those numbers were indistinguishable from zero.
4. Structural mismatches with a 10K account: one MES contract is 3.2x account notional (52% of account vol at 16% index vol),
   MNQ 5.2x, MGC 3.9x, SIL 6.6x — position sizing/vol targeting is impossible with them (consistent with the post-mortem note
   that a 2% max-risk-at-stop would disable all non-MET futures); EU stock round trips ~1% at small sizes; spot FX disabled.
5. Directions consistent with the evidence: monthly, ETF-based, multi-asset long/flat trend with portfolio vol target 5–6%
   (combination A/B), few parameters, lookback diversification, money-market ETF for the flat state (IBKR pays 0% on the first
   EUR 10K of cash), ~20–50 orders/yr. Existing infrastructure (IB execution, Telegram, dashboard, DB) is reusable; the
   scanner/score is the part the evidence does not support.
6. Paper-phase design: a 12-month gate "beat SPY + DD<10%" passes a zero-edge strategy ~1/3 of the time and a true-Sharpe-0.7
   strategy only ~55% (sec. 3b). Use paper trading to verify implementation (fills, costs, tracking error vs a pre-registered
   backtest), and judge edge from prior evidence + pre-registered backtest, not from a short live window.

## 7. Caveats and what was NOT done
- No long-history OHLCV was available (data/ohlcv/ and notes/01_ohlcv_manifest.md did not exist during this run); no family
  was re-backtested; no Yahoo access was used.
- MC (sec. 3) assumes iid returns (Gaussian / t4 / t4 + vol regimes); trend-following droughts are autocorrelated, so real
  drawdowns at a given Sharpe are likely worse than shown.
- Cost model: exchange/clearing fees, half-spreads and instrument vols are assumptions (stated in cost_model.py); futures
  prices are the bot DB's last prices on 2026-05-27, not today's.
- SG Trend 2023 annual return unverified (placeholder -4.2); 2024–2025 from secondary reports; 2021 from a blog.
- [B]-tagged sources (blogs/vendor audits) are lower weight; [M]-tagged items not re-fetched this session: Cooper-Cliff-Gulen 2008,
  Harvey-Liu-Zhu 2016, Moreira-Muir 2017, Daniel-Moskowitz 2016, Barroso-Santa-Clara 2015, Avramov-Chordia-Goyal 2006,
  Neely-Weller 2003, Bailey et al. 2014, Bouman-Jacobsen 2002, Brunnermeier-Nagel-Pedersen 2008, Jegadeesh-Titman 1993, AMP 2013.
- Tickers are indicative; verify ISIN/listing at IBKR before use (UCITS managed-futures ETF and WTEF are small/new funds).
- Repo untouched: `git -C <repo> status --porcelain` returned empty at the end of the run.
