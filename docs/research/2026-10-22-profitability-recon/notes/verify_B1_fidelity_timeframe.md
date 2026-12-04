# verify_B1_fidelity_timeframe — adversarial check (code-reading lens) of B1 gap 6 (US 5m live vs 1h backtest)

Claim: "The backtest was never daily ('1d' premise false at every sampled version; 1d only for VIX), but US stocks
were always backtested on 1h while live traded them on 5m. backtest_production_v2 has no --unified flag; main()
always runs run_unified(), and it used a legacy per-symbol run() until 02-14. 341 live trades (313 US + 28 India
ADRs) ran on an untested timeframe: net -1,435.8, median hold 1.8h."

Work dir: C:/Users/user/AppData/Local/Temp/claude/C--Users-user-OneDrive-Dokumente-13-Claude-ai-Personal-Tradebot/20ca5cfc-99be-4486-b6ab-7a3076fe9f95/scratchpad/recon/work/verify/B1_fidelity/timeframe/
(q_by_timeframe_orig.py = unchanged copy of work/B1_fidelity/q_by_timeframe.py). Python: tradebot env, `-I`.

## Verdict: WEAKENED (core gap real; several absolute statements false)

## What reproduces
- Cited loop (`git show $(git rev-list -1 --before="$d 23:59" main):backtests/backtest_production_v2.py | grep -c 'interval="1d"'`)
  -> 01-20: 0, 02-14: 0, 02-20: 1, 02-22: 1. HEAD l.540 is the only 1d fetch (VIX). REPRODUCED.
- q_by_timeframe_orig.py -> US_STOCK 5m/1h n=313 net -1,276.6 med 1.80h; EMERGING_STOCK 5m/1h n=28 net -159.2.
  Sum 341, net -1,435.8. REPRODUCED. Output: q_by_timeframe_orig_output.txt
- Every readable version of backtest_production_v2.py (27 commits 2026-01-19..05-06; 11c0b09 04-20 unreadable,
  git "mmap failed") uses 1h for US; every readable version of cpcv_multi_portfolio.py (24 commits 02-09..04-20)
  uses 1h for US (bpv2_scan.txt, cpcv_scan.txt). indicator_optimizer.py (NSGA-II) fetches 1h for all symbols
  (l.2342). config.yaml has no backtest-timeframe override. So the portfolio-level backtest + CPCV + NSGA that
  produced the Feb validation and the live params never saw 5m. CONFIRMED.
- Live 5m confirmed independently from the DB, not just from current code: live-logged ATR% (signals.components
  atr/signal_price) for the 114 5m-live symbols median 0.297% vs ATR(14)% 0.347% on the bot's own cached 5m frames
  (OHLCV/live_snapshot/5m) and 1.168% on 1h bars over 04-15..05-27; 113/113 symbols closer to 5m
  (v_atr_bar_compare.py). "validated"->"5m" in src/utils/watchlist.py at 02-11, 02-19, 02-20, 04-20, HEAD; the
  'validated' list (114) identical 02-25 -> 04-17 -> HEAD.

## What is false / overstated
1. "The backtest was never daily" — FALSE for the repo. backtests/backtest_v4_parity.py (created 01-28, in git
   01-30..deleted 02-14 c5e50a9) docstring: "Production: Crypto=4h, US stocks=5m ... Backtest: Crypto=4h, All
   stocks=1d" (P2-13 audit 2026-01-31), l.331 `interval = "4h" if is_crypto(sym) else "1d"`; backtests/
   unified_backtest_engine.py (+ run_unified_backtest.py, 02-02..02-11/14) l.353 same 1d rule. True only for
   backtest_production_v2 / cpcv_multi_portfolio.
2. "US stocks were always backtested on 1h" — FALSE as stated. backtests/cpcv_us_stock_selector.py
   (398459f 01-26 .. deleted c5e50a9 02-14): `yf.download(period="60d", interval="5m")` (l.568-571 @ec57137),
   N=5,k=1 purged CV, CONSERVATIVE rules, ATR stops/breakeven/tiered trailing, IBKR commissions; it produced the 15
   "CPCV selected top 15 ... January 2026" US symbols whose performance_summary still says timeframe '5m'
   (validated_watchlist.json). scripts/weekly_symbol_validator.py (01-12 .. HEAD) validates market "us" at 5m
   (l.109, l.288-290). V4-parity/unified engine ran US on 1d (item 1).
3. "backtest_production_v2 has no --unified flag" — false for cdf390d (2026-02-15 20:16): `--unified` (no-op,
   default already unified) + `--legacy` -> bt.run(); flags removed at 4781fb1 (02-16 08:59). Legacy per-symbol
   run() was the only path through c5e50a9 (02-14). (0058e50, a 02-19 docs commit on main, carries a stale legacy
   tree — history artifact.)
4. "28 India ADRs" — mislabelled: INFY 13 + WIT 2 (India) and VALE 7 + GGB 4 + BBD 2 (Brazil, added 02-15 as
   "Yahoo most-active", no backtest). All in the 'validated' (5m) list.
5. "ran on an untested timeframe" — overstated. v_5m_split_strict.py: 59/341 trades (11 symbols) were on the
   15 Jan-CPCV-5m-selected symbols: net -297.1, mean -5.04 $/trade, 95% CI [-12.30, +2.75] (cluster = symbol x
   entry day, 40 clusters, B=10,000). 282 trades (68 symbols) never 5m-tested: net -1,138.7, mean -4.04,
   CI [-7.24, -0.89] (183 clusters). All 341: mean -4.21, CI [-7.15, -1.27]. Median hold all 341 = 1.89h
   (1.80h is the 313-US subset). The Jan 5m test was per-symbol, CON-only, in-sample top-40 ranking of ~387
   candidates — it is not evidence of edge, but 5m was not "untested".

## Sampling / caveats
- 107 of 1,620 commits are unreadable here (`git ... fatal: mmap failed`), incl. 11c0b09 (bpv2 04-20) and the
  watchlist blobs at a9830a7/ab44ebf; version scans cover all readable commits that touch each file
  (names_by_commit.txt built with git diff-tree per commit).
- "Tested on 5m" set = 15 symbols from pre-expansion trading_profiles.us_market_hours ∪ performance_summary
  timeframe '5m' (542650e + HEAD). The 23 US/ADR symbols added 02-15 (pre-expansion list of 38) have no 5m
  record and are counted as untested.
- Live-timeframe attribution uses HEAD watchlist; the 'validated' list did not change 02-25..HEAD (on-disk edits
  by the validator during the window cannot be excluded, but the ATR check above independently confirms 5m).

## Reproduce
cd "<work dir>"
"C:/Users/user/anaconda3/envs/tradebot/python.exe" -I q_by_timeframe_orig.py
"C:/Users/user/anaconda3/envs/tradebot/python.exe" -I v_5m_split_strict.py
"C:/Users/user/anaconda3/envs/tradebot/python.exe" -I v_live_atr_tf.py
"C:/Users/user/anaconda3/envs/tradebot/python.exe" -I v_atr_bar_compare.py
git show ec5713770dde:backtests/cpcv_us_stock_selector.py | grep -n 'interval="5m"'
git show 21590a2f3e7b:backtests/backtest_v4_parity.py | sed -n 14,26p
git show cdf390d4e:backtests/backtest_production_v2.py | grep -n -- '--unified\|--legacy\|bt.run'

## Final checks (after advisor review)
- cpcv_parameter_optimizer.py l.2991 `interval="1d"` is `yf.Ticker("^VIX")` (download_vix_data) -> "1d only for
  VIX" holds for the current validation stack.
- `git merge-base --is-ancestor <c> main` = yes for 0020c74 (v4_parity add), 31f9d4c (unified_backtest_engine add),
  398459f (cpcv_us_stock_selector add), 21590a2, ec57137, 683adbd, c5e50a9 -> the 1d and 5m backtests lived on main.
- Ranking of corrections: substantive = (a) 5m was tested once, per-symbol (Jan selector, CON-only, in-sample top-N
  of ~387; its 59 live trades also lost, CI incl. 0 -> no evidence the 5m test had value) and the weekly validator
  tests "us" at 5m; (b) Jan repo backtests (v4_parity, unified_backtest_engine) ran all stocks on 1d, and the P2-13
  docstring shows the 5m-live vs non-5m-backtest mismatch was audited and knowingly accepted on 2026-01-31 (this
  strengthens the core point). Cosmetic = `--unified` (true at HEAD; one-day 02-15 nuance), "India ADRs" label,
  1.89h vs 1.8h.
- git -C "<repo>" status --porcelain -> empty (re-checked at end).
