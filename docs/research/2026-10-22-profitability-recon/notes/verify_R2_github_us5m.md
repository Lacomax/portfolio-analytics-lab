# verify_R2_github_us5m — adversarial check of R2_github claim "US/leveraged 5m config never validated"

Claim: live US_STOCK/LEVERAGED_ETF = 5m was never validated; CPCV used 1h for US; Yahoo refuses 5m > ~60d,
so a 12-month 5m validation on Yahoo data is impossible. Consistent with B1 gap #4 and P1 probes.
Work dir: C:/Users/user/AppData/Local/Temp/claude/C--Users-user-OneDrive-Dokumente-13-Claude-ai-Personal-Tradebot/20ca5cfc-99be-4486-b6ab-7a3076fe9f95/scratchpad/recon/work/verify/R2_github/us5m_claim/

## Code reading (HEAD 39e8faf)
- CONFIRMED src/utils/timeframe.py:20-21 US_STOCK/LEVERAGED_ETF -> "5m"; per-symbol override first (l.40-41);
  src/utils/watchlist.py:27-28 maps watchlist key "validated" (114 US syms) -> "5m". fec6106 (2026-04-20) refactor
  preserved semantics (old ladder ended with `return "5m"`), so 5m held for the whole live window.
- CONFIRMED backtests/cpcv_multi_portfolio.py:171-173 "validated" -> interval "1h"; no CLI flag overrides interval
  (args l.1378-1430: portfolio/quick/compare-only/verbose/workers/skip-*/staged/signal-every-n). Download = yf.download
  start=now-370d (l.198-224) -> 5m would be impossible here anyway.
- Other long-horizon stacks also 1h for US: backtest_production_v2.py l.660-669 ("us_stocks": "1h", --months default 3),
  indicator_optimizer.py l.2342 (period="6mo", interval="1h"), indicator_optimizer_config.py l.89 (purge 24 x 1h).

## COUNTER-EVIDENCE to "never validated" (5m validations DID exist, but short and selection-type)
- backtests/cpcv_us_stock_selector.py (added 398459f 2026-01-26, deleted c5e50a9 2026-02-14): "5-fold purged CV",
  purge 78 bars (=1 day @5m), embargo 39; download period="60d", interval="5m" (l.568-571, 613); CONSERVATIVE rules
  only; costs = commission + spread + slippage (l.162-166). Commit msg: "Evaluates 387 US symbols on 60-day 5min data
  ... Only 40/387 produced tradeable signals ... US watchlist reduced from 387 to 16 (Elite + Strong tiers)".
  data/validated_watchlist.json keeps its output: performance_summary (14 US syms, "timeframe": "5m", cpcv_rank,
  composite) and trading_profiles.us_market_hours.selection_method "CPCV (Lopez de Prado) - January 2026".
- scripts/weekly_symbol_validator.py l.109 MARKET_CONFIG us = {"interval": "5m", "months": 2}; fetch_data l.288-290
  ticker.history(period="60d", interval="5m"); run_portfolio_backtest l.576-752 = UnifiedSignalScorer + 2xATR stop /
  3xATR target / breakeven, 50-bar max, flat 0.3% RT cost, pass if PF>=1.0, WR>=35%, DD<=25%, >=10 trades.
- scripts/strategy_backtester.py l.291 run_symbol_backtest(symbol, days=60, interval="5m").
=> "never validated" is too strong; correct statement: never validated on more than ~60 days of 5m, never with
   the Apr-May 2026 parameter set / 5-portfolio logic, and only as an in-sample symbol screen (top 16 of 387).
- weekly_symbol_validator is DEAD since 71aee48 (2026-02-14): it deleted docs/*_watchlist_candidates.json, and
  extract_symbols_from_file (l.181-183) returns [] when the file is missing -> nothing can be validated at HEAD.
- c5d3289 (2026-02-20, v3.69.0) added +73 US symbols; commit body lists only infrastructure (no backtest/validator).

## Live trades by timeframe (q_us5m_trades.py -> q_us5m_trades.out; DB ?mode=ro; HEAD watchlist = live-window
## watchlist: last commit to it 0ad106d 2026-04-17, live entries 04-15..05-22)
- 5m list = 114 symbols: 107 US_STOCK + 7 EMERGING ADRs; ZERO LEVERAGED_ETF symbols -> leveraged ETFs never traded live
  (0 trades with AssetClass LEVERAGED_ETF). TZA (3x bear) was in the Jan-16 5m selection, later replaced by M2K-FUT.
- 341 trades on 5m symbols (313 US + 28 ADRs), net -1,435.8 (matches B1 q_by_timeframe):
  JAN16 (5m-screened, 11 symbols traded): 59 trades (17.3%), gross -148.6, fees 148.5, net -297.1
  other pre-expansion (542650e list, provenance unknown): 86 US + 13 ADR = 99 trades, net +40.5
  post-expansion (added 2026-02-20, no validation): 168 US + 15 ADR = 183 trades (53.7%), net -1,179.1
  (counts are trades, not independent observations: 5 portfolios share the scanner.)

## Runtime evidence of backtest intervals (q_backtest_caches.py / q_precomputed.py, pickles read-only)
- data/backtest_cache/precomputed_symbols.pkl (2026-02-15, unified-engine SymbolData, 102 syms): ('us','1h') x15,
  e.g. BA 1h 1771 bars 2025-02-10 -> 2026-02-13 (12 months). No 5m object.
- data/backtest_cache/production_v2_ohlcv.pkl (2026-05-06): keys (sym, interval): 169 x 1h, 244 x 4h, 0 x 5m.
- data/indicator_opt/ohlcv_cache.pkl (2026-05-06, NSGA-II): US syms 1h, 2025-11-06 -> 2026-05-06.

## Yahoo re-execution (probe_5m_limits.py -> probe_5m_limits.out, run 2026-10-22 ~19:46 UTC, 13 requests)
- period=60d 5m: 4,678 bars = 60 SESSIONS (first 2026-07-30, ~84 calendar days) -> range=60d means 60 sessions.
- period=max 5m: client converts to 60 calendar days (history.py l.161-162) -> 43 sessions from 2026-08-24.
- start=now-59d OK (43 sessions); start=now-62d ERROR; chunk 2026-06-24..08-17 (all older than 60d) ERROR;
  period=70d / 1y ERROR; all with Yahoo text "The requested range must be within the last 60 days."
- CPCV code path (yf.download start=now-370d) with 5m -> EMPTY (+ same error); with 1h -> 1,762 bars / 255 sessions.
- 15m has the same 60-day cap. TQQQ 5m 60d fine (60 sessions).
=> Yahoo cannot supply >~60 sessions of 5m retroactively, and chunking older windows is refused. CONFIRMED.
- The bot did not archive 5m forward: ohlcv_cache.put() overwrites; live 5m files hold 5 sessions (P1).
- Scope note: impossibility is Yahoo-specific. The repo has an IBKR historical path with "5 mins" bars
  (hybrid_fetcher.py l.226-238, l.746) — not used (data_source.primary=yahoo) and not tested here (no IB connection).

## Citation check
- "B1's gap #4" is mis-numbered: in notes/B1_fidelity.md the US 5m-vs-1h item is gap #6 (gap #4 = exit/fill geometry).
- yfinance history.py:159-164 cited correctly (5m max -> 5,184,000 s = 60 days at l.161-162).
- Watchlist stability: in-window backup data_post_cutover_backup_20260427T0741/validated_watchlist.json has the same
  git blob (ed346fd) as HEAD; the pre-04-17 blob (ec8e7b1) is unreadable (git "mmap failed" on the OneDrive pack).
  Only 37/892 trades (4.1%) entered before 2026-04-17 10:00 UTC, so bucket counts are at most marginally affected.
  The leveraged-ETF result uses AssetClass on traded symbols (registry), so it does not depend on the watchlist.

## VERDICT: WEAKENED (reran = yes)
Holds: live US on 5m; CPCV/production/NSGA-II all 1h for US (code + on-disk caches); Yahoo refuses 5m beyond ~60
days on every route tried (range, start/end, older chunks, CPCV download path) -> 12-month 5m on Yahoo impossible.
Overstated/wrong: (1) leveraged ETFs never traded live (0 in the 5m universe, 0 trades); (2) "never validated" is
literally false: a 60-day 5m purged-CV screen (cpcv_us_stock_selector.py, 398459f, 2026-01-26) selected the US core
list (16 of 387, CONSERVATIVE rules, January params) + weekly 60d 5m validator (dead since 02-14); but these
were selection screens on ~60 days, not validation of the Apr-May configuration, and covered only 59/341 (17.3%) of
live 5m trades; 183/341 (53.7%) were on symbols added 2026-02-20 with no validation at all; (3) "B1 gap #4" should be
gap #6. 12-month 5m test needs another source (IBKR 5-min history path exists in hybrid_fetcher, untested here).
Final `git status --porcelain`: empty.
