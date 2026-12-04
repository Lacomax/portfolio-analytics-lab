# R2_github — External tooling & evidence scan (GitHub + web)

Status: DONE (sections 0-8; synthesis in section 8 at the end). Date of research: 2026-10-22.
Scripts/data: C:/Users/user/AppData/Local/Temp/claude/C--Users-user-OneDrive-Dokumente-13-Claude-ai-Personal-Tradebot/20ca5cfc-99be-4486-b6ab-7a3076fe9f95/scratchpad/recon/work/R2_github/

## 0. In-repo baseline (what external tools would replace/augment) — code facts

- Installed (tradebot env): ib_async 2.1.0, yfinance 1.3.0, pandas 3.0.2, numpy 2.4.4, scipy 1.17.1, pymoo 0.6.1.6, scikit-learn 1.8.0, polars 1.37.1.
  NOT installed: skfolio, vectorbt, quantstats, backtesting, nautilus_trader, statsmodels, numba.
  (cmd: tradebot python -c importlib.metadata.version(...))
- In-house "CPCV" is NOT combinatorial: `backtests/cpcv_parameter_optimizer.py:2642-2648`
  `get_cpcv_paths()` docstring "Generate C(N,1) = N CPCV paths" -> leave-one-fold-out purged K-fold
  with N_FOLDS=5 (line 189). True CPCV (Lopez de Prado AFML ch.12) uses C(N,k) splits with k>=2
  and phi = k/N * C(N,k) backtest paths.
- Parameter selection = argmax OOS Sharpe over the whole grid
  (`backtests/cpcv_multi_portfolio.py:777` and `cpcv_parameter_optimizer.py:3493`
  `sorted(results, key=lambda r: r.oos_sharpe, reverse=True)`), grids of 5,184-15,552 combos
  (data/cpcv_results/comparison_2026-02-22.md). No Deflated Sharpe, no PBO/CSCV anywhere in
  src/ backtests/ cli/ scripts/ (grep -i "deflated|pbo|cscv|haircut" -> 0 hits).
  Overfit flag = heuristic IS/OOS Sharpe ratio > 2.0 (adaptive), `cpcv_multi_portfolio.py:545-560`.
- "ROBUST" label = best-by-OOS-Sharpe row that is not flagged overfit and has consistency >= 0.6
  (`cpcv_multi_portfolio.py:790-797`). In comparison_2026-02-22.md CONSERVATIVE (-0.035),
  CARVER (-0.070), HYBRID (-0.033) are labelled ROBUST with NEGATIVE OOS Sharpe.
  -> The validation layer, not just the strategy, is the gap external tooling should fill.

## 1. Repo health snapshot (gh api, 2026-10-22)

Script: work/R2_github/repo_meta.sh -> work/R2_github/meta_backtest.tsv, meta_validation_ibkr_data.tsv
(cmd: `bash repo_meta.sh <out.tsv> owner/repo ...`; fields: stars, license, archived, pushed_at,
last default-branch commit, latest GitHub release). PyPI dates via https://pypi.org/pypi/<pkg>/json.

| Repo | Stars | License | Last commit | Latest release (date) | Notes |
|---|---|---|---|---|---|
| nautechsystems/nautilus_trader | 30.6k | LGPL-3.0 | 2026-10-22 | v2.0.0rc7 (2026-10-15, pre-release); last stable v1.231.0 (2026-08-02) | v1 Cython -> v2 Rust/PyO3 cutover in progress; v2 wheels Windows x86_64, Py 3.13-3.14; IB adapter "stable" |
| polakowo/vectorbt | 9.5k | Apache-2.0 + Commons Clause (NOASSERTION) | 2026-10-19 | v1.2.0 (2026-10-19); v1.0.0 2026-04-22 added optional Rust engine | v1.2.0 requires pandas>=3.0.3, numpy>=2.4.6, numba>=0.66, Py 3.11-3.14 (pandas-3 native) |
| kernc/backtesting.py | 9.1k | AGPL-3.0 | 2026-08-05 | PyPI 0.6.6 (2026-07-22) | single-asset only; loose pins |
| stefan-jansen/zipline-reloaded | 2.0k | Apache-2.0 | 2026-10-17 | 3.2.0 (2026-10-18) | pins pandas<3.0 on Py<3.14 -> needs separate env |
| QuantConnect/Lean | 22.2k | Apache-2.0 | 2026-10-21 | lean-cli 1.0.230 (2026-10-15) | C# engine, Python algos; local runs need Docker |
| edtechre/pybroker | 3.6k | Apache-2.0 + Commons Clause (NOASSERTION) | 2026-10-20 | lib-pybroker 2.0.2 (2026-10-20) | pandas>=2.2,<4; numba |
| microsoft/qlib | 49.6k | MIT | 2026-10-08 | v0.9.8 GitHub (2026-10-08); PyPI pyqlib 0.9.7 (2025-08-15) | ML alpha research (A-share daily focus) |
| pmorissette/bt | 3.0k | MIT | 2026-10-20 | 1.4.1 (2026-10-10) | allocation/rebalance backtester (good for ETF rotation / risk parity) |
| nkaz001/hftbacktest | 5.0k | MIT | 2025-12-23 | py 2.4.4 (2025-12-10) | tick/L2 HFT market-making: NOT relevant |
| ranaroussi/quantstats | 7.7k | Apache-2.0 | 2026-09-27 | 0.0.86 (2026-09-27) | tearsheets; pandas>=2.0 |
| mementum/backtrader | 23.5k | GPL-3.0 | 2023-04-19 | none | unmaintained 3.5y: avoid |
| stefan-jansen/pyfolio-reloaded / empyrical-reloaded | 0.6k / 0.1k | Apache-2.0 | 2026-10-17 | 0.10.0 / 0.7.0 | reporting |
| skfolio/skfolio | 2.5k | BSD-3 | 2026-10-22 | v1.9.13 (2026-10-22) | CombinatorialPurgedCV, WalkForward |
| esvhd/pypbo | 144 | AGPL-3.0 | 2026-07-06 | no releases | PBO/CSCV (+PSR/DSR helpers) |
| eslazarev/purged-cross-validation | 58 | MIT | 2026-10-16 | v0.1.11 | new (created 2026-05), sklearn-compatible purge/embargo/CPCV |
| sam31415/timeseriescv | 289 | MIT | 2022-02-15 | none | stale |
| hudson-and-thames/mlfinlab | 4.9k | proprietary | public code frozen 2021-12-01 | - | went closed/paid: do not depend |
| baobach/mlfinpy | 89 | MIT | 2026-10-11 | 0.1.2 (2024-10-09) | small mlfinlab-alternative |
| ib-api-reloaded/ib_async | 1.8k | BSD-2 | main 2025-12-06; branch next-protobuf 2026-10-15 | PyPI 2.1.0 (2025-12-08); GitHub tag missing (#228) | maintained fork of archived erdewit/ib_insync (archived, last 2024-03-14) |
| IbcAlpha/IBC | 1.6k | GPL-3.0 | 2026-09-01 | 3.24.2 (2026-08-21) | **ARCHIVED / RETIRED 2026-09-01** (README + Discussion #347) |
| gnzsnz/ib-gateway-docker | 1.3k | MIT | 2026-10-21 | ibgateway-latest@10.51.1d (2026-10-21) | bundles IBC; Linux containers |
| extrange/ibkr-docker | 389 | none | 2026-10-21 | 10.51.1d | alt image |
| Voyz/ibeam | 860 | Apache-2.0 | 2026-09-20 | v0.5.13 | Client Portal (web API) auth keeper |
| pst-group/pysystemtrade (was robcarver17) | 3.6k | GPL-3.0 | 2026-10-16 | 1.8.3 (2026-09-30) | Carver's live futures system on IBKR |
| ranaroussi/yfinance | 25.6k | Apache-2.0 | 2026-10-18 | 1.7.0 (2026-08-26) | Tradebot pinned at 1.3.0 |
| databento/databento-python | 306 | Apache-2.0 | 2026-10-21 | v0.88.0 | |
| massive-com/client-python (ex polygon-io) | 1.5k | MIT | 2026-10-20 | v2.9.0 | Polygon rebranded to Massive |
| hydrosquall/tiingo-python | 320 | MIT | 2025-06-22 | v0.16.1 (2025-04-05) | client slowing |
| EodHistoricalData/EODHD-APIs-Python-Financial-Library | 93 | MIT | 2026-10-20 | v1.3.2 | |
| pydata/pandas-datareader (Stooq reader) | 3.3k | BSD | 2026-07-21 | v0.11.1 (2026-06-24) | |

Env compatibility (tradebot env = Python 3.12.12, pandas 3.0.2, numpy 2.4.4; base = Py 3.12.7, pandas 2.3.3):
- vectorbt 1.2 needs pandas 3.0.3+/numpy 2.4.6+/numba 0.66 -> minor bump of the tradebot env (no numba there today).
- zipline-reloaded pins pandas<3 -> base-like separate env. nautilus v2 needs Py 3.13+ -> separate env.

## 0b. CPCV numbers reconciliation + metric units (code)

- On-disk reports: data/cpcv_results/comparison_2026-02-{14,15,22,27}.md. NONE reproduces the background
  figures "MAX 0.30, SMART 0.25, HYBRID 0.24, CON 0.09, CARVER 0.05" (those appear only in the user's
  auto-memory MEMORY.md "CPCV Status", described as a 452-symbol staged run; no matching file in repo
  outside archive/: `grep -rn "0\.301"` -> only unrelated hits).
  - 02-14 (91 sym): CON 0.072, SMART 0.243, CARVER 0.060, HYBRID 0.227, MAX 0.380 (all ROBUST)
  - 02-15 (91 sym): CON 0.071, SMART 0.235, CARVER 0.077, HYBRID 0.248, MAX 0.373 (all ROBUST)
  - 02-22 (91 sym): CON -0.035 ROBUST, SMART 0.086 ROBUST, CARVER -0.070 ROBUST, HYBRID -0.033 ROBUST, MAX 0.255 OK
  - 02-27 (452 sym): only CON run, grid 16, -0.049 ROBUST.
- UNITS: "OOS Sharpe" = mean(per-trade return)/std(per-trade return), pooled over all symbols of a fold,
  averaged over the 5 folds (`backtests/cpcv_multi_portfolio.py:483-487, 525-530`). It is a PER-TRADE,
  non-annualised ratio, not a time-series Sharpe; "MaxDD%" is the mean of per-symbol drawdowns
  (`p_dd_sum/p_dd_n`, line ~499), which is why it shows 0.2-0.9%. Do NOT compare with SPY Sharpe.
- Sign inconsistency worth flagging to quant agents: 02-22 CON has OOS "Sharpe" -0.035 yet Net PnL +$15,779;
  all 5 CON path Sharpes are negative (-0.03..-0.05) while 4/5 path PnLs are positive, and "Consistency 80%"
  follows the DOLLAR PnL (`cpcv_multi_portfolio.py:536` comment "consistency (net_pnl-based)"). So the ROBUST
  label rests on a different metric than the Sharpe printed next to it (per-trade % return vs $ PnL disagree in sign).

## 4. IBKR tooling health

### IBC (TWS auto-login/restart) — RETIRED
- IbcAlpha/IBC README: "This project has been retired, as of 1 September 2026"; repo archived (read-only).
  Reason: maintainer (Richard King, 73) stepping down, Discussion #347 (2026-03-24).
  https://github.com/IbcAlpha/IBC/discussions/347
- Last releases: 3.24.0 (2026-06-19: passkey auth support, new PAUSE command = shut down keeping session
  so restart needs no re-auth), 3.24.1 (2026-07-02: Java 17), 3.24.2 (2026-08-21: "support the latest
  versions of TWS and Gateway (ie 10.48 onwards)"). Announced IBC 4.0 final release never shipped.
- Installed (read-only listing, no IB connection): C:/IBC/version = "3.23.0"; C:/IBC/StartTWS.bat:32
  `set TWS_MAJOR_VRSN=1037`; newest log C:/IBC/Logs/IBC-3.23.0_TWS-1037_.txt last written 2026-05-27 16:26 (bot
  shutdown day); C:/Jts has 1037 and 1044. Whether IB still accepts TWS build 10.37 in Oct-2026 is UNVERIFIED (no
  login since 2026-05-27); IBC 3.24.2 notes call 10.45 the current stable (Aug-2026); gnzsnz tags 10.51.1d latest.
- => Tradebot's IBC 3.23.0 (2025-07-03) does NOT support TWS/Gateway >= 10.48. Tradebot pins TWS Offline
  1037 (CLAUDE.md). When IB forces a newer minimum TWS build, Tradebot must move to IBC 3.24.2 (final,
  unsupported) or an alternative. Tradebot code coupled to IBC: src/utils/ibc_command.py (RESTART via
  CommandServer port 7462), ColdRestartTime, hard-kill ladder.
- Successors (none dominant as of 2026-10-22): XYUU/IBC fork (8 stars, last commit 2026-08-11; original
  author voiced concerns in #347), code-hustler-ft3d/ibg-controller (39 stars, MIT, v0.16.2 2026-10-13,
  Linux/Docker headless Gateway only, pyatspi2 -> not native Windows), gnzsnz/ib-gateway-docker issue #366
  "IBC deprecation" still OPEN (32 comments, last 2026-09-06).
  Alternative without IBC: TWS/Gateway built-in daily auto-restart (needs weekly manual re-auth on Sunday).
- IMPACT IS CONDITIONAL: high for 24/7 unattended intraday trading (today's design); LOW if the diagnosis moves to
  daily/monthly rebalancing, where a weekly manual login (or orders placed once a day) is tolerable.

### ib_async (Tradebot pins >=2.1.0; installed 2.1.0)
- Confirmed maintained fork of archived erdewit/ib_insync (archived, last commit 2024-03-14). Org ib-api-reloaded.
- BUT: main branch frozen since 2025-12-06; PyPI 2.1.0 published 2025-12-08 (GitHub tag missing, issue #228);
  no PyPI release in ~10.5 months. Active work on branches `next` (2026-05..07) and `next-protobuf`
  (2026-10-15) toward v3.0 (Decimal|None numerics, commission->commissionAndFees, NamedTuple->frozen
  dataclass, MaxClientVersion 178->226, protobuf). Guide: docs/migration/v3.md on next-protobuf
  (saved work/R2_github/ib_async_v3_migration.md).
- v3 guide section 7b claims v2.x silent bugs vs modern TWS (server>=192..196): errorMsg reqId mis-shift,
  reqHistoricalDataAsync could hang (HISTORICAL_DATA_END), commissionReport-before-execDetails dropped,
  AccountValue UNSET sentinel 1.797e308 surfacing as NetLiquidation. UNVERIFIED claims from an unreleased
  branch; installed 2.1.0 has MaxClientVersion=178 (ib_async/client.py:89), so negotiation is capped below the
  server>=192 gates and most of these items cannot trigger in 2.1.0 -> NOT used as a key claim.
  Tradebot already guards commission <1e6 (src/ibkr/orders.py:837-856) — consistent with sentinel issues.
- Open issues relevant to Tradebot:
  - #240 (2026-10-15, open): order bound to a dead clientId is un-cancellable (Error 10147) but still fills
    hours later. Tradebot's connector falls back through client IDs base..base+5
    (src/ibkr/connector.py:330, 351-372) and does not use clientId 0 / reqAutoOpenOrders (grep: 0 hits) ->
    IB bracket stops placed under one ID can become un-modifiable after a reconnect on a fallback ID.
  - #230 (open): Execution.time decoded in host local zone when TimezoneTWS unset (installed decoder.py:468-474
    confirms naive->astimezone). Tradebot never sets TimezoneTWS (grep 0 hits); it uses trade.log time first
    and fills[-1].time only as fallback (src/ibkr/orders.py:885-899) -> low impact (TCA timestamps).
  - #217 (closed 2026-05-14, fix only on dev branch): informational Error 10349 marked orders as Cancelled.

## 2. Item 1 — backtesting frameworks: fidelity evidence (source-cited)

| Framework | Fill timing (evidence) | IBKR commission model | Sessions/calendars | Multi-asset portfolio | Verdict for Tradebot |
|---|---|---|---|---|---|
| Lean (QuantConnect) | event-driven; `Common/Orders/Fills/EquityFillModel.cs:199-200,389-391`: stop orders that gap through fill at the OPEN of the new bar (realistic gap handling) | `Common/Orders/Fees/InteractiveBrokersFeeModel.cs`: equities ONLY Market.USA ($0.005/sh, $1 min, 0.5% cap) and India; any other equity market -> `KeyNotFoundException` (lines 145-156). Covers CME/EUREX futures, FX, options, CFD. | market-hours database per exchange (Equity/Forex/Crypto exchange classes) | yes | Highest live-fidelity for US stocks + CME futures; EU stocks/UCITS need custom fee model + own data; local runs need Docker (lean-cli). Heavy. |
| nautilus_trader | `docs/concepts/backtesting/bar-execution.md`: orders submitted from on_bar "arrive only after all four points for that bar" (= next-bar execution); resting stops fill at synthetic O/H/L/C points with `bar_adaptive_high_low_ordering`; requires ts_init = bar CLOSE | generic FeeModel family (`crates/execution/src/models/fee.rs`: fixed, per-contract, maker/taker); no IB-specific schedule found by code search | DST doc, instrument status; IB adapter "stable" | yes | Best intrabar-stop realism (relevant to ATR trailing/breakeven). But v1->v2 cutover (v2.0.0rc7, 2026-10-15), Py 3.13+, steep learning curve. |
| backtesting.py | default fills at NEXT bar open (source-verified); `trade_on_close=True` uses prev close (backtesting.py:919-927) | `commission` may be a callable(order_size, price) (line ~1149) + `spread` | none | NO: API takes one OHLCV DataFrame per Backtest (README/API; not source-verified) | Quick per-symbol sanity checks only; AGPL. |
| vectorbt 1.2 | `Order.price: float = np.inf` (vectorbt/portfolio/enums.py:1504); docstring lines 1553-1554: "If np.inf, replaced by the current close", "-np.inf ... current open" => default = same-bar close; shift signals 1 bar and use price=-np.inf for next-open fills | `fees` (%), `fixed_fees`, `slippage` per order (no tiered min/max natively) | none | yes (cash sharing, groups) | Fast vectorized screener for thousands of param combos / symbols; easy to introduce look-ahead. Commons Clause license. |
| pybroker 2.0 | `buy_delay=1`, `sell_delay=1` default (config.py:107-108) = next bar | `fee_mode` enum or callable(FeeInfo)->Decimal (config.py:98) | none | yes | Built-in walk-forward + bootstrap metrics (bootstrap_samples=10_000). Good mid-fidelity daily harness. Commons Clause. |
| zipline-reloaded 3.2 | event-driven; VolumeShareSlippage/FixedSlippage (src/zipline/finance/slippage.py) | PerShare/PerContract/PerTrade/PerDollar (src/zipline/finance/commission.py:144-362) | `exchange-calendars>=4.2.4` dependency (pyproject.toml:69) | yes | Mature daily-equity research; pandas<3 pin -> separate env; bundle ingestion friction. |
| bt 1.4 | rebalance at bar close (allocation algos) (NOT source-verified) | commission fn (NOT source-verified) | none | yes | Ideal for low-turnover ETF allocation (dual momentum, risk parity) on daily/monthly data. |
| qlib | ML factor pipelines, daily (NOT source-verified) | generic | China A-share defaults (NOT source-verified) | yes | Not relevant (ML stock ranking, CN data). |
| vectorbt.pro | private paid repo (polakowo/vectorbt.pro not inspectable via gh) | - | - | - | NOT evaluated. |
| hftbacktest | tick/L2 queue simulation | maker/taker | n/a | n/a | Not relevant. |
| quantstats / pyfolio-reloaded | reporting only | - | - | - | quantstats for tearsheet vs SPY benchmark: cheap add. |
| backtrader | - | - | - | - | unmaintained since 2023-04-19: avoid. |

## 3. Item 2 — validation tooling (source-cited)

- skfolio `CombinatorialPurgedCV(n_folds=10, n_test_folds=8, purged_size, embargo_size)`
  (src/skfolio/model_selection/_combinatorial.py:192-197) with `n_splits`, `n_test_paths`, `get_path_ids()`,
  `summary()`; also `optimal_folds_number()`. Index generator usable outside sklearn estimators.
  BSD-3, release 1.9.13 on 2026-10-22. n_test_folds must be >= 2 (line 209) — i.e. TRUE CPCV, unlike Tradebot's C(5,1).
- esvhd/pypbo (AGPL-3.0, last commit 2026-07-06): `pbo()` (CSCV), `psr()`, `dsr()`, `dsr_from_returns()`,
  `minTRL()`, `minBTL()`, `expected_max()` (pypbo/pbo.py:60-595). Complete toolkit; AGPL -> keep as
  separate private tool, or re-implement the closed-form DSR/PSR (~40 lines with scipy, already installed).
- eslazarev/purged-cross-validation (MIT, created 2026-05, v0.1.11): young, sklearn-compatible purge/embargo/CPCV.
- mlfinlab: public repo frozen 2021-12 then closed/paid -> not an option. mlfinpy (MIT) small/young.
- Walk-forward: pybroker `walkforward()`, skfolio `WalkForward`, vectorbt splitters.
- Recommendation: (a) true CPCV e.g. N=10, k=2 -> 45 splits, 9 paths; (b) DSR with N_trials = grid size
  (5k-39k) or an effective N from clustering correlated trials; (c) PBO via CSCV on the T x N matrix of
  per-period returns of all grid configs; (d) report time-series (daily) Sharpe annualised, not per-trade.
  Effort: ~1-2 days on top of existing precompute caches. Risk: low (offline only).

### ib_async additional verification
- #217 (Error 10349 treated as cancel): installed 2.1.0 `wrapper.py:1609` warningCodes lacks 10349; fixed only on
  branch `next` (wrapper.py:242-250 there) -> not in any PyPI release. Tradebot sets TIF explicitly
  (src/ibkr/orders.py:213-215, 291, 355-391) -> low exposure.
- Community standard: pst-group/pysystemtrade pins `ib_async>=2,<3` (pyproject.toml:29) -> v3 is expected breaking.
- Practical: stay on 2.1.0, pin `<3` in pyproject (Tradebot has `>=2.1.0` with no upper bound -> a future v3 PyPI
  release would be pulled by a fresh install: Decimal|None numerics would break float arithmetic on fills).

## 5. Item 4 — data sources (survivorship-free history), relevance to a UCITS/US-stock/CME-micro universe

| Source | What it covers | Survivorship-free? | Fit for Tradebot's future universe | Evidence |
|---|---|---|---|---|
| Yahoo (yfinance 1.3 installed; 1.7.0 latest 2026-08-26) | global daily, intraday | NO (delisted tickers disappear) | live feed only; intraday caps: 5m = 60 days, 1h/4h = 730 days (server-side, P1 probe_ranges*.py; client default history.py:159-164); data glitches: random zero volumes (issue #2686, 2026-01), intraday history outage (#2706, 2026-02), 1h vs 1d split mismatch (#1876) | gh |
| Norgate Data | US/AU/CA stocks + futures | YES for US in Platinum/Diamond tiers (delisted + historical index constituents) | Windows-only updater + `norgatedata` Python pkg (fits the OMEN laptop); no EU stocks/UCITS | norgatedata.com/subscribe, /ndu-overview.php |
| EODHD | global EOD incl. XETRA/LSE/Euronext ETFs | delisted retained (delisted=1 flag; 60,191 US, 9,587 Frankfurt, 4,077 LSE as of Sep-2026) | best single source for UCITS ETF + EU history; XETRA requires "All World Extended"; ticker-reuse trap reported (incoherency.co.uk/notes/20260507) | eodhd.com/financial-apis/review-delisted-stock-companies-data |
| Massive (ex-Polygon, rebrand eff. 2025-10-30) | US stocks/options/indices, flat files | US delisted included (not re-verified) | US single stocks only; Starter ~$29/mo (3rd-party report) | fisd.net/polygon-io-is-now-massive |
| Databento | CME Globex MDP3 since 2010, US equities venues | contract-level (no continuous-series survivorship issue) | best for CME micro futures history/roll research; $125 free credits; usage-based | databento.com/datasets/GLBX.MDP3 |
| Tiingo | US EOD | (not verified) | US only; python client slowing (last commit 2025-06-22) | gh |
| Stooq (pandas-datareader) | free daily, multi-country | NO guarantee | quick free cross-check only | gh |
| IBKR historical (reqHistoricalData) | what IB trades incl. UCITS ETFs | NO (no delisted) | already wired via ib_async; fine for recent-history checks of exactly-tradable instruments | - |

Note: most UCITS ETFs have short histories (many launched 2009-2019); backtests of UCITS rotation need index or
US-ETF proxies for pre-launch periods, then a splice -> document the proxy explicitly.

## 6. Item 3 — open-source low-turnover strategies with documented OOS/live results

- GitHub search (work/R2_github/search_strategies.txt; queries: dual momentum, TSMOM futures, trend following
  futures backtest, risk parity etf, UCITS ETF momentum, tactical asset allocation backtest, live trading results
  IBKR): NO repo with a credible, documented live/OOS track record. Top "dual momentum" repos are 2020-era bots
  (johnhou13579/Dual-Momentum-Trading-Bot 60 stars, last push 2020-10-05, TD Ameritrade). UCITS-specific: 0 repos.
- Only credible open-source + live combination: pst-group/pysystemtrade (Carver; GPL-3.0; release 1.8.3
  2026-09-30; IBKR via ib_async). Futures trend/carry; capital-hungry (R1_reddit S53: Carver's cheap-futures
  example needs ~GBP 40k) -> not feasible at EUR 10k except as a design reference (forecast scaling, buffering,
  vol targeting). Carver's live P&L reviews (qoppac.blogspot.com) not verified for 2025 in this session.
- Verdict: INSUFFICIENT EVIDENCE from GitHub; the OOS evidence for these families is academic/post-publication
  (covered by R3_evidence §2.1-2.5). Use bt / pybroker to re-run them on survivorship-aware data.

## 7. Item 5 — intraday technical scoring on Yahoo data

- Code fact (cross-check of B1/P1): live US_STOCK and LEVERAGED_ETF timeframe = "5m" (src/utils/timeframe.py:20-21),
  but CPCV universe uses "1h" for US stocks (backtests/cpcv_multi_portfolio.py:171-173). Yahoo rejects 5m requests beyond ~60 days
  (P1_ohlcv.md item 4, probe_ranges*.py: "1h/4h > 730d and 5m > 60d are rejected by Yahoo"; yfinance's client default
  for period='max' mirrors this, scrapers/history.py:161-164), so a 12-month 5m validation is impossible on Yahoo: the traded US
  configuration was never validated. (P1 also documents the forming last bar used by the scorer, unified_scorer.py:600.)
- Literature: Marshall, Cahan & Cahan (2008, J. Empirical Finance 15(2):199-210): 7,846 rules on 5-minute SPY
  2002-2003; significant before data-snooping control, none after (per CXO summary; paper paywalled).
  Bajgrowicz & Scaillet (2012, JFE 106(3):473-491): with FDR control, best rules not identifiable ex ante and
  in-sample performance "completely offset by low transaction costs". Schulmeister (2008/09 WIFO): technical
  models unprofitable on daily S&P since early 1990s, profitable gross on 30-min 1983-2007 (contrasting, gross).
  -> Consistent with Tradebot's live result: gross ~ -3.9k, fees 4.2k on 892 trades.
- Yahoo intraday data quality issues on GitHub: zero volumes (#2686), outages (#2706), 1h vs 1d inconsistencies (#1876).

## 8. Synthesis — recommendations (what it replaces/augments, effort, risk), ranked

1. VALIDATION LAYER (replace argmax-OOS + IS/OOS heuristic). The core fix is NESTED selection: inside each split,
   choose parameters on the TRAIN folds only, then record that choice's TEST-fold result; the OOS estimate is the
   distribution of those test results. Today the train folds play no part in selection (argmax of OOS Sharpe over the
   grid), so more folds alone (C(10,2) instead of C(5,1)) or a DSR on top would NOT remove the leak. PBO via CSCV
   (pypbo.pbo or ~60 local lines; Bailey, Borwein, Lopez de Prado & Zhu 2017, SSRN 2326253) directly measures how
   bad the current argmax-on-OOS practice is, which is why it belongs here, not as just another metric. Add Deflated
   Sharpe (pypbo.dsr or ~40 local lines; Bailey & Lopez de Prado 2014, SSRN 2460551) with N_trials = grid size or
   an effective N, and report an annualised DAILY Sharpe of the portfolio equity curve vs SPY / UCITS proxy
   (quantstats). Splits: combinatorial purge+embargo is ~30 lines of itertools (or MIT eslazarev/purged-cross-validation);
   keep skfolio CombinatorialPurgedCV as the reference implementation only (it pulls scikit-learn>=1.6, scipy>=1.15.2,
   cvxpy-base, clarabel; tradebot env sklearn is broken per T1 section 4). Implementing it by REPLACING
   get_cpcv_paths() + the IS/OOS heuristic (cpcv_parameter_optimizer.py:2642-2796, cpcv_multi_portfolio.py:545-560)
   fits the repo's PR net-negative rule. Effort S (1-3 days, reuses cpcv_entry_precompute caches). Risk low (offline).
2. LOW-TURNOVER RESEARCH HARNESS (augment, do not replace live engine). bt 1.4.1 (allocation/rebalance; MIT) for
   ETF rotation / risk parity; pybroker 2.0.2 (next-bar fills by default, callable IB-style fees, built-in
   walk-forward + bootstrap) for daily signal strategies; vectorbt only as a screener (same-bar close default ->
   shift signals; 0.28.5 for pandas<3 env, 1.2 needs pandas>=3.0.3 + numba>=0.66). Effort M (1-2 weeks incl. data).
   Risk: Commons Clause licences (personal use fine); look-ahead mistakes in vectorbt.
3. HIGH-FIDELITY CROSS-CHECK only if an intraday strategy survives (1): nautilus_trader (best bar-level stop
   simulation; but v2 RC since 2026-08-21, Py 3.13+; use v1.231 in a separate env) or Lean (IB fee model covers
   US equities + CME/EUREX futures, NOT EU equities; Docker). Effort L. Risk: high learning curve; low value now.
4. IBC RETIREMENT (infra stays, but its restart supervisor rests on a retired component). Impact conditional: high
   for unattended intraday trading, low if the strategy becomes daily/monthly. Short term: IBC 3.23.0 + TWS 1037 are
   installed (C:/IBC/version, StartTWS.bat:32) but IB acceptance of build 1037 today is unverified; before real money test IBC 3.24.2 (final; required for
   TWS/Gateway >= 10.48; adds PAUSE command) or Gateway-in-Docker (gnzsnz image bundles IBC; ibg-controller
   alternative), and make src/utils/ibc_command.py degrade gracefully. Effort M. Risk medium (uptime of live account).
5. ib_async HYGIENE. Pin `ib-async>=2.1.0,<3` (pyproject has no upper bound; v3 changes numerics to Decimal|None);
   set `ib.TimezoneTWS` (issue #230); avoid client-ID fallback for an account with resting IB brackets or rebind
   orders via clientId 0 / reqAutoOpenOrders (issue #240). Effort XS. Risk low.
6. DATA. EODHD for EU/UCITS + US with delisted (watch ticker reuse); Norgate (Windows) if US single stocks;
   Databento for CME micro futures history; Yahoo stays as live feed only. Effort S. Cost ~EUR 20-60/month
   (pricing not verified on official pages). Risk low.
DO NOT ADOPT: backtrader (dead since 2023-04), hftbacktest (HFT/L2), qlib (ML on CN A-shares), mlfinlab (closed),
nautilus v2 RC in the bot env.

## Sources (URLs)
- https://github.com/IbcAlpha/IBC (README retirement) ; https://github.com/IbcAlpha/IBC/discussions/347 ;
  https://github.com/IbcAlpha/IBC/releases/tag/3.24.2 ; https://github.com/gnzsnz/ib-gateway-docker/issues/366 ;
  https://github.com/code-hustler-ft3d/ibg-controller ; https://github.com/XYUU/IBC
- https://github.com/ib-api-reloaded/ib_async (issues #217 #228 #230 #240; branch next-protobuf docs/migration/v3.md) ;
  https://pypi.org/project/ib_async/ ; https://github.com/erdewit/ib_insync (archived)
- https://github.com/nautechsystems/nautilus_trader (MIGRATION_V2.md, docs/concepts/backtesting/bar-execution.md)
- https://github.com/QuantConnect/Lean (Common/Orders/Fees/InteractiveBrokersFeeModel.cs, Common/Orders/Fills/EquityFillModel.cs)
- https://github.com/polakowo/vectorbt (releases v1.0.0 2026-04-22 .. v1.2.0 2026-10-19; vectorbt/portfolio/base.py)
- https://github.com/kernc/backtesting.py ; https://github.com/edtechre/pybroker ; https://github.com/pmorissette/bt ;
  https://github.com/stefan-jansen/zipline-reloaded ; https://github.com/ranaroussi/quantstats ; https://github.com/microsoft/qlib ;
  https://github.com/nkaz001/hftbacktest ; https://github.com/mementum/backtrader
- https://github.com/skfolio/skfolio (src/skfolio/model_selection/_combinatorial.py) ; https://github.com/esvhd/pypbo ;
  https://github.com/eslazarev/purged-cross-validation ; https://github.com/hudson-and-thames/mlfinlab
- https://github.com/pst-group/pysystemtrade (pyproject: ib_async>=2,<3)
- https://github.com/ranaroussi/yfinance (issues #1876 #2686 #2706)
- https://norgatedata.com/subscribe ; https://norgatedata.com/ndu-overview.php ;
  https://eodhd.com/financial-apis/review-delisted-stock-companies-data ; https://incoherency.co.uk/notes/20260507.html ;
  https://fisd.net/polygon-io-is-now-massive ; https://databento.com/datasets/GLBX.MDP3/futures/GC ; https://databento.com/docs/quickstart
- https://ideas.repec.org/a/eee/jfinec/v106y2012i3p473-491.html (Bajgrowicz & Scaillet 2012) ;
  https://ideas.repec.org/a/eee/empfin/v15y2008i2p199-210.html (Marshall, Cahan & Cahan 2008) ;
  https://cxoadvisory.com/?p=1253 ; https://wifo.ac.at/?p=111781 (Schulmeister)
- https://www.toptradersunplugged.com/trend-following-performance-report-october-2025/ (SG Trend Oct-2025 +1.41%, "challenging first half")
