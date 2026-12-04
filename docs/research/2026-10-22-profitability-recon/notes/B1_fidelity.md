# B1_fidelity — Does the backtest/optimizer test the strategy that traded live?

Status: FINAL. Repo HEAD 39e8faf (main), read-only. Feb-run code pinned to 1275910 (2026-02-22) / a0cc613
(2026-02-23 11:14): every behaviour cited below for the Feb validation is present in those versions too.
Scripts: C:/Users/user/AppData/Local/Temp/claude/C--Users-user-OneDrive-Dokumente-13-Claude-ai-Personal-Tradebot/20ca5cfc-99be-4486-b6ab-7a3076fe9f95/scratchpad/recon/work/B1_fidelity/
Python: "C:/Users/user/anaconda3/envs/tradebot/python.exe" <script> (DB opened read-only `?mode=ro`).

## Verdict
No. The optimisation stack never tested the strategy that traded, and — more fundamentally — the February
validation never showed edge: the on-disk 2026-02-22 report has NEGATIVE OOS Sharpe (bootstrap CI entirely < 0)
for CONSERVATIVE, CARVER and HYBRID and still labels them "ROBUST". The params that went live (v3.80.0,
"9 CPCV parameter updates from staged optimization run") came from `--staged` mode, which is pure in-sample
selection on a gross-of-fee Sharpe, priced EU equities at ~1/8 of their real IB cost, has no Friday/EOD exits,
checks exits only on bar closes, drops all shorts, and tested US stocks on 1h bars while live traded 5m.
Dollar splits below OVERLAP (calendar exits 54.6%, EU 63%, post-expansion symbols 71% of the same -$8,133);
they are not additive and none is a causal counterfactual.

## Ranked gaps

### 1. Validation statistics: "ROBUST" is a label, not evidence (selection on OOS, in-sample staged run, no DSR)
- data/cpcv_results/comparison_2026-02-22.md (standard mode, "91 symbols, 12 months"): OOS Sharpe CON -0.035
  (95% CI -0.042..-0.030), CARVER -0.070 (-0.136..-0.007), HYBRID -0.033 (-0.045..-0.021), SMART +0.086,
  MAX +0.255 -> CON/SMART/CARVER/HYBRID "ROBUST", MAX "OK". CON: all 5 path Sharpes negative but $ PnL positive
  in 4/5 paths (the $ and % metrics contradict each other). Overfit share CARVER 89%, HYBRID 37%, CON 31%.
  02-14/02-15 reports: all ROBUST with 0.06-0.38.
- Label = not is_overfit AND consistency >= 0.6 (cpcv_multi_portfolio.py l.788-797; same at 1275910 l.768-774);
  consistency = share of paths with net_pnl > 0 (cpcv_parameter_optimizer.py l.625-631); is_overfit = IS/OOS
  Sharpe ratio > ~2 (cpcv_multi_portfolio l.545-571). No significance test.
- Winner = max OOS Sharpe over the whole grid (cpcv_multi_portfolio l.777-786, l.1889-1890): test folds are used
  for selection; train folds are used only for the overfit filter, never for fitting.
- Trials [count_trials.py]: standard grids 5,184 / 15,552 / 11,664 / 8,748 / 8,748 = 49,896 per run (80,514 on
  02-14/02-15 when MAX had 39,366); staged 702 per portfolio = 3,510; plus NSGA-II indicator search
  (pop 150 x 50 gen per market), plus symbol/timeframe selection on backtest results, plus >= 4 recorded runs.
- DSR: not implemented (`grep -rn "deflat|DSR|PSR" backtests/ src/` -> nothing), contrary to project memory.
- "CPCV" = purged 5-fold with k=1 (C(5,1)=5 paths; cpcv_parameter_optimizer l.2642-2648), not combinatorial.
  Purge 24 bars for all non-crypto (l.192) = ~8 trading days on EU 4h, 1 day on 1h; purge/embargo apply only to
  the train side, which matters only for the overfit flag.
- Staged mode (the live-param source; CHANGELOG v3.80.0): run_staged_cpcv (l.1129-1344; at a0cc613 l.1089+)
  evaluates every combo on all 5 calendar windows and keeps the best average Sharpe (l.1265-1289) = in-sample;
  no purge; VIX fixed 20.0 (l.998); Sharpe from Trade.pnl_pct = Position.get_pnl_pct (src/core/types.py
  l.274-283) = GROSS return (unified_engine l.303, l.630; cpcv_multi_portfolio l.1114). Staged mode emits no
  ROBUST/OK status at all and no staged JSON is on disk, so the ROADMAP.md l.19 / memory line "staged ... all 5
  ROBUST, MAX 0.301 ..." cannot have come from that code path and is not reproducible.
- Standard mode simulates each symbol independently with its own $10K (cpcv_parameter_optimizer l.1909-1960;
  its docstring l.1929-1935 lists missing circuit breakers, cooldown, correlation, signal-aware, session hours)
  and pools per-trade % returns; futures $ PnL omits the contract multiplier (l.2536-2541).

### 2. Cost model of the February validation understated non-US equity costs ~8x
- Until 8b49cc7 (2026-04-29, PR #52) all stocks incl. EU/UK used the US IBKR-Pro tier ($0.005/sh, $1 min,
  spread 0.01%, slippage 0.01%; `git show 8b49cc7^:config.yaml` l.528-549). Its commit message: 23 EU trades,
  real IB $18.04/RT vs paper $2.24 (8.04x); US 1.14x; futures 1.40x. All Feb CPCV/staged runs used the old tier.
- Current EU tier: ~1.02% RT on $2,000 (fixture: $20.42). Live EU stocks: 337 trades, gross -2,214, fees 2,902,
  net -5,116 [q_by_timeframe.py]; all live fees $4,229 = 108% of the gross loss [q_live_trades.py].
  Combined with gap 1 (gross Sharpe objective) the validation was structurally blind to cost.

### 3. Calendar-forced exits are not modelled (28.6% of live trades)
- unified_engine.py has no EOD/Friday exit (docstring l.7 claims one; same at 0199e52/a0cc613); only an
  exchange-holiday entry block (l.716-722). evaluate_exit has no calendar exits. Live: exit_pipeline.py
  l.771-800; config.yaml overnight_holding l.1116-1146.
- [q_calendar_exits.py] 255/892 (28.6%) FRIDAY_CLOSE*/EOD_CLOSE* — 14 label variants; the brief's ~23% counted
  only the top labels in 00_db_schema.txt (208). gross -2,729.8, fees 1,709.7, net -4,439.5; mean -17.41 $/trade,
  95% CI [-23.63, -11.56] (cluster bootstrap by symbol x exit day, 137 clusters). EOD closes are partly
  rule-selected losers (loss > 2%), so this is not the causal cost of the rule.
- Fixture [fixture_unified_engine.py]: EU long entered Thu 15:00 UTC is held through the Friday window and the
  weekend; exits Monday END_OF_PERIOD.

### 4. Exit monitoring, entry timing and fill geometry
- Unified engine checks exits only at bar CLOSE (unified_engine l.372, l.445; highs/lows never read): fixture
  low 95.0 through a 95.5 stop, close 99.8 -> no exit. Live checks every scan (~4-5 min) at the live tick.
  Standard CPCV uses high/low touches but fills exactly at the stop on gaps (cpcv_parameter_optimizer l.2358-2371).
- Entries: backtest fills at close[k] of the decision bar (unified_engine l.699). Live EU entries happen a median
  50 min into the 4h bin (p25 38, p75 149, p90 199 min; 92% > 30 min; n=249 EU trades on .DE/.PA/.L/.AS/.MC/
  .MI/.SW/.CO/.ST) [entry_timing_and_divergence.py], at the live tick, while score/stop/target stay anchored to
  the snapshot taken ~3.5 min after the bin opened (cache TTL 4h; entry_pipeline l.98-119, l.766-832).
- Live hold times: median 5.7 h, p25 1.8 h, p10 0.7 h [q_live_trades.py]; on 4h bars the engine cannot hold
  less than one bar.

### 5. Universe / selection bias
- "validated" lists were picked on backtest results (validated_watchlist.json trading_profiles: "CPCV selected
  top 15"; performance_summary*; not_profitable). 2026-02-20 (c5d3289) expanded 160 -> 452 symbols without
  validation; Feb CPCV ran on 91 symbols.
- [q_universe_split.py; pre-expansion set = git 542650e] post-expansion symbols: 489 trades, net -5,795.9, mean
  -11.85 $/trade, 95% CI [-18.91, -4.75]; pre-expansion "validated": 403 trades, gross -410.5, net -2,336.9,
  mean -5.80, CI [-13.40, +2.91] (cluster = symbol x entry day). Neither shows edge.

### 6. US timeframe: live 5m vs backtest 1h (premise "1d" was never true)
- Live: src/utils/watchlist.py l.27-28 ("validated" -> 5m). Backtest: backtest_production_v2 l.660-669 and
  cpcv_multi_portfolio l.171-173 -> 1h. Sampled versions 2026-01-20 .. 2026-05-07: US always 1h; legacy per-
  symbol `run()` until 02-14, `run_unified()` from 02-20; `interval="1d"` appears only from 02-20 and only for
  VIX (HEAD l.540); no `--unified` flag in any sampled version (`git log -S` fails here with "mmap failed", so
  versions were sampled by date with git rev-list/show).
- [q_by_timeframe.py] 341 live trades on 5m (313 US + 28 India ADRs), net -1,435.8, median hold 1.8 h.

### 7. Live vs completed-bar signal divergence (cause not isolated) and cadence
- Code fact: scanner.py l.637-650 scores the fetched df with no last-bar drop (l.893 comment acknowledges -1 is
  "the current incomplete bar", UI flags only). TTL 4h=14400 s, 1h=3600 s, 5m=300 s (ohlcv_cache.py l.21-27).
- [forming_bar_score.py, 40 of 146 EU symbols, 2,118 pairs] corr 0.949; identical (|diff|<0.5) only 33.5%,
  within 5 pts 58.6%, >= 15 pts 20.8%; 12.1% of live long-eligible decisions not eligible on completed bars
  (CI 8.5-16.5%). Cause not isolated (partial last bar vs delayed Yahoo feed vs revisions vs history start);
  live volume_mult median 0.78 suggests the last row is mostly complete, not a 3-min stub.
- Cadence: backtest scores every 6th bar (signal_every_n=6) -> 1 opportunity/symbol/24 h on 4h; live every scan.

### 8. Other (smaller / unquantified)
- Unified engine drops all shorts (l.363-368; fixture -> 0 trades); live had 80 shorts, net -1,536.9.
- Live gates absent from engine: commission_threshold_pct, min_profit_fee_ratio, max_risk_at_stop_pct
  (entry_pipeline l.1099-1125), sector regime, dynamic correlation (engine only static CORRELATED_PAIRS),
  adaptive ATR trailing (exit_pipeline l.804-826), signal-aware hold v2, EOD entry block (l.378-406).
- backtest_production_v2 scores CFDs with the generic scorer (l.437-441) vs live CfdIndexScorer (scanner l.96-99).
- Same-day VIX close applied intraday (backtest_production_v2 l.483-484): mild look-ahead.
- DD breaker double-counts fees (unified_engine l.902-904; t.pnl already net l.629/646): conservative.
- Scorer is causal (no center=True / shift(-k) / resample in src/signals, src/indicators); EMAs only (no SMA200),
  so 60-day live history vs 12-month backtest history is not material.

## Tier-2 / branch status
- origin/fix/backtest-engine-fidelity-gaps (3e88376) is not an ancestor of main but its content is in main via
  squash PR #65 (205f6fd, 2026-05-06): `git diff origin/fix/backtest-engine-fidelity-gaps main --
  backtests/unified_engine.py backtests/market_params.py` is empty. It fixed only per-portfolio daily-loss CB,
  initial-capital DD and holidays — none of gaps 1-7.
- v3.141.0 Tier-2 items (forming-bar drop, Friday entry gate, backtest EOD/fill honesty): not implemented
  (no change to unified_engine.py or scanner since 2026-05-06/05-13).
- The repo's own engine was already negative: a 2026-05-06 run showed HYBRID -$2,965 / 29.7% MaxDD over 3 months
  (commit 3e88376 message; CHANGELOG v3.137.4).

## Reproduce
cd C:/Users/user/AppData/Local/Temp/claude/C--Users-user-OneDrive-Dokumente-13-Claude-ai-Personal-Tradebot/20ca5cfc-99be-4486-b6ab-7a3076fe9f95/scratchpad/recon/work/B1_fidelity
"C:/Users/user/anaconda3/envs/tradebot/python.exe" -I q_live_trades.py
"C:/Users/user/anaconda3/envs/tradebot/python.exe" -I q_calendar_exits.py
"C:/Users/user/anaconda3/envs/tradebot/python.exe" -I q_universe_split.py   (watchlist_pre_expansion_542650e.json = git show 542650e:data/validated_watchlist.json)
"C:/Users/user/anaconda3/envs/tradebot/python.exe" -I q_by_timeframe.py
"C:/Users/user/anaconda3/envs/tradebot/python.exe" fixture_unified_engine.py
"C:/Users/user/anaconda3/envs/tradebot/python.exe" count_trials.py
"C:/Users/user/anaconda3/envs/tradebot/python.exe" forming_bar_score.py 40   (~95 s; first 40 EU symbols alphabetically)
"C:/Users/user/anaconda3/envs/tradebot/python.exe" -I forming_bar_volume.py
"C:/Users/user/anaconda3/envs/tradebot/python.exe" -I entry_timing_and_divergence.py
Sampling disclosed: forming_bar_score uses 40/146 EU symbols and current config indicator params (v3.141.0 did
not touch scorer params); entry timing uses 249 EU trades with the listed suffixes (AssetClass EU total 337).
