# verify_R2_github_us5m_empirical — adversarial check (empirical lens)

Claim (R2_github): US stock + leveraged-ETF config that traded live (5m bars) was never validated; CPCV used 1h for US
stocks; Yahoo refuses 5m history beyond ~60 days, so a 12-month 5m validation on Yahoo data is impossible.
Consistent with B1 gap #4 and P1 probes.

Work dir: C:/Users/user/AppData/Local/Temp/claude/C--Users-user-OneDrive-Dokumente-13-Claude-ai-Personal-Tradebot/20ca5cfc-99be-4486-b6ab-7a3076fe9f95/scratchpad/recon/work/verify/R2_github/us5m_empirical/
(P1's probe_ranges.py / probe_ranges2.py copied there unchanged before any variant was written.)
Python: "C:/Users/user/anaconda3/envs/tradebot/python.exe" -I <script>   (yfinance 1.3)
Status: IN PROGRESS (written incrementally)

## Log
- [code, re-read HEAD 39e8faf] timeframe.py:20-21 US_STOCK/LEVERAGED_ETF -> "5m" CONFIRMED; but explicit watchlist mapping wins
  (watchlist.py:27-28 "validated" -> "5m"); cpcv_multi_portfolio.py:171-173 "validated" -> "1h" CONFIRMED.
- [counter-evidence 1: leveraged ETFs did not trade] No leveraged ETF (config.yaml leveraged_etfs + core/constants.py sets, 22 tickers)
  in ANY validated_watchlist.json list at HEAD (file unchanged since 0ad106d 2026-04-17); DB trades: 0 rows, DB signals: 0 rows
  (344 distinct scanned symbols); legacy v4_decisions.jsonl and paper_trading_v4.json: 0 matches.
  => "leveraged-ETF configuration that traded live (5m)" is false for the live window; the LEVERAGED_ETF->5m mapping is dead code there.
- [counter-evidence 2: 5m US validation DID exist, in-sample/short] git 398459f (2026-01-26) "Add CPCV US stock selector":
  backtests/cpcv_us_stock_selector.py, 387 US symbols on Yahoo 60-day 5m data (period='60d', interval='5m', l.541-542/582),
  5 folds, purge 78 / embargo 39 bars, CONSERVATIVE rules, composite ranking -> US watchlist 387 -> 16. Deleted in c5e50a9
  (2026-02-14 "project cleanup (dead backtests...)"). Its output survives in data/validated_watchlist.json:
  performance_summary = 14 US symbols with "timeframe": "5m", cpcv_rank, composite; trading_profiles.us_market_hours
  "timeframe 5m ... CPCV selected top 15 ... TZA replaced by M2K-FUT", "selection_method: CPCV (Lopez de Prado) - January 2026".
  Also scripts/weekly_symbol_validator.py (still at HEAD): MARKET_CONFIG us = 5m / 60d (l.109, l.288-290), per-portfolio
  backtest with the UnifiedSignalScorer, 2xATR stop / 3xATR target / BE +0.75%, 0.3% cost, PF>=1, WR>=35, >=10 trades.
  And 40113b3 (2026-01-04) interval_optimization_test.py "15m optimal (PF 9.18 vs 5m PF 2.34)".
  Caveat: none of these fits anything on train folds (fixed rule evaluated per fold), selection is top-k in-sample on <=60 days,
  pre-Feb params, and the Jan-selected set (14-16 symbols) != live 'validated' (114, +73 US added 2026-02-20 unvalidated).
- [citation] B1 gap #4 is "Exit monitoring, entry timing and fill geometry"; the US 5m-vs-1h gap is B1 gap #6 -> mis-citation.

## Empirical re-execution (2026-10-22 ~19:47-19:50 UTC; yfinance 1.3.0, pandas 3.0.2)
Commands (cwd = work/verify/R2_github/us5m_empirical/):
  "C:/Users/user/anaconda3/envs/tradebot/python.exe" -I probe_ranges.py   > probe_ranges.out    (P1 copy, unchanged)
  "C:/Users/user/anaconda3/envs/tradebot/python.exe" -I probe_ranges2.py  > probe_ranges2.out   (P1 copy, unchanged)
  "C:/Users/user/anaconda3/envs/tradebot/python.exe" -I probe_5m_window.py > probe_5m_window.out (my variant)
  "C:/Users/user/anaconda3/envs/tradebot/python.exe" -I -B us5m_trades.py   > us5m_trades.out
  "C:/Users/user/anaconda3/envs/tradebot/python.exe" -I -B repo_5m_span.py  > repo_5m_span.out
Yahoo results (reproduced P1, plus alternatives):
- AAPL 5m range=60d: n=4678, 60 sessions, first 2026-07-30 13:30 UTC (= 60 TRADING days ~ 84 calendar days).
  AAPL 5m period='max' (client converts to now-60 calendar days, history.py:161-162): n=3352, 43 sessions, from 2026-08-24.
  AAPL 5m range=70d / 90d: Yahoo error "5m data not available for startTime=... The requested range must be within the last 60 days."
- Live window explicit start/end 2026-04-15..2026-05-28: 5m REJECTED for AAPL, BA (live-traded), TQQQ (leveraged ETF), via both
  Ticker.history and yf.download (the bot's call path) -> same Yahoo error; 15m and 30m also rejected (yfinance maps 30m->15m).
  Control 1h same window: OK (n=210, 30 sessions).
- 12-month window (2025-10-22..2026-10-22): 5m REJECTED (history + download); control 1h OK (n=1740, 251 sessions).
- Boundary with explicit start: now-59d OK (43 sessions), now-61d REJECTED. => hard server-side cap: ~60 calendar days by
  period1/period2, ~60 sessions via range=60d. Ticker-independent (AAPL/BA/CTEV/TQQQ).
- 1h/4h > 730d also rejected (SAP.DE 1000d/3y/5y), 1h 2y/730d OK — the 1h CPCV 12-month download is feasible, a 5m one is not
  (cpcv_multi_portfolio.download_universe calls ticker.history(start=end-12m, interval=...) at a0cc613 l.219 and HEAD).
- No long 5m archive anywhere in the repo: 345 *5m* parquet files (data/ohlcv_cache + 2 backup copies, 115 each), max span 7 days,
  earliest bar 2026-02-12, latest 2026-05-22 (repo_5m_span.out).
CPCV interval for 'validated' (US) = "1h" verified via git show at 2ccc962 (02-15), 0128dcf (02-16), 1275910 (02-22), a0cc613 (02-23), HEAD;
  staged mode uses the same load_symbol_universe/download_universe (a0cc613 main l.1500-1503, l.1575-1585).

## Live 5m book (us5m_trades.out; exports/trades.parquet == DB trades on id/symbol/pnl_net, 892/892; tf via get_timeframe)
- tf_live x tf_cpcv: 5m x 1h = 341 trades / 79 symbols / net -1,435.8 (313 us_stock + 28 emerging ADRs); 1h x 1h 133 / -1,507.1;
  4h x 4h 418 / -5,190.0. Every live-5m trade was on a symbol the CPCV universe evaluated at 1h.
- all live-5m: gross -593.2, fees 842.6, net -1,435.8; mean -4.21 $/trade, 95% cluster-bootstrap CI [-6.97, -1.57] (244 clusters, B=4000).
- of which on Jan-26 5m-selected symbols (16-name list, 14 still in 'validated'): 59 trades / 11 symbols, net -297.1,
  mean -5.04 [-12.45, +2.76]; on never-5m-tested symbols: 282 trades / 68 symbols, net -1,138.7, mean -4.04 [-6.99, -1.14].
  => 83% of the live 5m trades (282/341) were on symbols that never saw any 5m test (added 2026-02-20 expansion).
- leveraged ETFs: 0 trades (asset_class==leveraged_etf: 0). TZA was #11 in the Jan 5m selection, later "replaced by M2K-FUT".
- git status --porcelain after runs: empty.
- US 'validated' list history: 16 picked by the Jan-26 5m selector; 38 at 542650e (2026-02-17; +22 incl. AAPL/AMZN/NVDA/TSLA not in
  the Jan selection); 110 at c5d3289 (2026-02-20 "US Stocks +73", no validation step in the commit); 114 at HEAD. 14/114 are Jan-5m-selected.
  (wl_542650e.json, wl_c5d3289.json in the work dir; `git show 0058e50:`/`c5d3289~1:` fail: path not tracked there.)

## Verdict: WEAKENED
Spine reproduced: Yahoo rejects 5m (and 15m/30m) for any window older than ~60 calendar days (60 sessions max via range=60d),
for any ticker and both yfinance entry points; the live window and any 12-month window are unobtainable at 5m from Yahoo while
1h works; no >7-day 5m archive exists in the repo; the multi-portfolio CPCV (standard + staged, all Feb commits + HEAD) ran US at 1h,
and every one of the 341 live-5m trades was on a symbol CPCV evaluated at 1h.
Corrections: (1) leveraged ETFs never traded or were even scanned in the live window (0 trades, 0 signals, in no watchlist list);
(2) "never validated" is too absolute: 5m tests existed (Jan-26 CPCV US selector 398459f on 60-day Yahoo 5m, deleted c5e50a9;
weekly_symbol_validator us=5m/60d; 40113b3 interval test) but they were in-sample fixed-rule screens on <=60 days with pre-Feb
params, covering 14/114 live US symbols and 59/341 live-5m trades (282/341 = 83% on never-5m-tested symbols); the live combination
(symbols x v3.80+ params x 5m) was never validated out-of-sample; (3) "B1 gap #4" should read B1 gap #6.
Context: live-5m book 341 trades, net -1,435.8 (17.7% of -8,132.8), mean -4.21 $/trade, cluster CI [-6.97, -1.57].
Status: FINAL

## Scope qualifications (after advisor review)
- Leveraged ETFs: 0 trades covers the full 892-trade window; 0 signals covers only 2026-04-28..05-27; "no leveraged ETF in any live
  watchlist key" holds from 0ad106d (04-17) on and at 542650e (02-17); the a9830a7 version (in force 04-15/16) could not be read
  (`git show a9830a7:data/validated_watchlist.json` -> "fatal: mmap failed"). Leveraged ETFs WERE 5m-tested in January (TZA #11 in
  the Jan-26 selection; DUST/JDST/SOXL/SOXS/LABD/LABU evaluated and dropped) and then never traded, so the claim is inverted for them.
- Run evidence exists only for the Jan-26 selector (398459f commit message, docs/WATCHLIST_STATUS.md@398459f, watchlist
  performance_summary). weekly_symbol_validator.py (us=5m/60d) and 40113b3 interval_optimization_test.py show 5m code paths existed;
  no run artifact was found for the current US list. Selector output backtests/results/cpcv_us_top40.json is not on disk.
- Jan-selected vs never-5m-tested live 5m trades are statistically indistinguishable (CIs overlap); the split is coverage only.
- Yahoo traffic: ~30 requests total (7 + 9 + 14 cases) with 1 s sleeps.
