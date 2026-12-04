# verify_B1_fidelity_exitfill_code — adversarial check of B1 exit/fill-model claim (code-reading lens)

Claim: unified engine evaluates exits only at bar close (highs/lows never read): a 4h low through the stop that
closes above it does not exit; entries fill at close[k] of the decision bar. Live monitors at the tick every ~4-5 min;
EU entries median 50 min into the 4h bin (p75 149, p90 199; 92% >30 min) at a drifted price, stop/target anchored to
bar snapshot. Live median hold 5.7h (p25 1.8h), below one 4h bar.

Work dir (copies made unchanged from work/B1_fidelity/ before any change):
C:/Users/user/AppData/Local/Temp/claude/C--Users-user-OneDrive-Dokumente-13-Claude-ai-Personal-Tradebot/20ca5cfc-99be-4486-b6ab-7a3076fe9f95/scratchpad/recon/work/verify/B1_fidelity/exitfill_code/

## Log
- Re-ran (tradebot python, my copies): fixture_unified_engine.py -> SAP.DE long entry 100.00 (Thu 15:00 bar), bar+1 low 95.0
  < stop 95.5, close 99.8 -> NO exit; closed END_OF_PERIOD Mon 100.30 (CON and CARVER). REPRODUCED. (fixture_unified_engine_rerun.txt)
- entry_timing_and_divergence.py -I -> EU n=249, min into 4h bin p10 31 / p25 38 / med 50 / p75 149 / p90 199; 92.0% >30.
  REPRODUCED (entry_timing_rerun.txt). q_live_trades.py -I -> durations p10 0.72 p25 1.82 p50 5.67 p75 24.56 p90 48.07 h.
  REPRODUCED (q_live_trades_rerun.txt).
- Code (HEAD 39e8faf): unified_engine l.372 / l.445 current_price = closes[bar]; `grep highs|lows` -> only dataclass
  fields l.83-84, never read. l.699 entry_price = closes[bar_idx]*fx. CONFIRMED. Callers: backtest_production_v2 l.444-495
  and cpcv_multi_portfolio l.960-1001 compute signal on df.iloc[:i+1] and store at index i (no shift) -> fill at close of
  the signal bar. Staged mode (_staged_fold_worker l.1084-1126, run_staged_cpcv l.1129+) uses UnifiedSimulator -> the
  live-param source has close-only exits.
- Fill geometry nuance (exit_engine l.437-492): stop trigger needs close<=stop and fills at min(close, stop) = the close
  (gap-down filled at the close, i.e. worse than the stop); target trigger needs close>=target and fills AT the target
  (excess above target forfeited). Trailing high-water = highest CLOSE (update_price_tracking(current_price)) in backtest
  vs highest 1m-bar sample in live.
- Standard CPCV (cpcv_parameter_optimizer l.2141 entry=closes[bar_idx]; l.2358-2371 hit if bar_low<=stop, exit_price =
  stop exactly; ordering stop->trail->target within a bar). CONFIRMED (CPU path; GPU path not inspected/broken now).
- Live exit price: exit_pipeline.update_all_positions l.1225 scanner.get_current_price -> PriceFetcher.get_price =
  yfinance history(period=1d, interval=1m) last Close, 30 s cache (config timing.price_cache_seconds). Exits evaluated
  once per run_cycle (paper_trader_v4 l.1841) before the 5-10 min scan; loop sleeps timing.scan_interval_seconds=60.
  signals table shows SAP.DE scans at 07:03:03, 07:06:47, 07:10:56 -> ~4 min cadence. So "tick" = latest Yahoo 1m bar
  close (possibly exchange-delayed), sampled once per ~4-5 min cycle; intra-cycle lows are also invisible live.
- POTENTIAL COUNTER-EVIDENCE: live entry stop floor (entry_pipeline l.808-829) re-anchors stop AND target to the live
  entry price whenever |live entry - signal stop| < stop_atr_minimum*ATR. stop_atr_minimum for EU = 4.5 in all 5
  portfolios (config.yaml l.171, 196, 214, 238, 259). ENTRY decision rows show rr_ratio exactly 1.68 (BT-A.L, P911.DE,
  IFX.DE) -> consistent with re-anchoring. Testing systematically next.
- Feb code (git show a0cc613:backtests/unified_engine.py): same (l.366/439 close, l.688 entry=close; highs/lows only
  fields); a0cc613 exit_engine l.417 min(close, stop), l.450/456 target fill = target. GPU kernel (gpu_kernels.py
  l.136-153) same touch->fill-at-stop as CPU standard path. backtest_production_v2 at HEAD only has run_unified.
- REFUTES SUB-CLAUSE "stop and target anchored to the bar snapshot" [anchor_check.py -> anchor_check_output.txt]:
  all 404 ENTRY decisions (2026-04-28..05-27) joined to the scan row that produced them (median lag 14.7 s).
  signals.price = live tick (state_manager.save_signals l.1214 uses sig["price"] first), components.signal_price =
  bar snapshot, components.atr. EU (n=110, all 5 portfolios): 0/110 stop+target equal snapshot levels x fx;
  110/110 have stop = live entry -/+ exactly 4.5 x snapshot ATR and rr == signal rr (entry_pipeline l.808-829 floor,
  stop_atr_minimum 4.5 for EU in all 5 portfolios). Non-EU n=294: 112 snapshot-anchored (HYBRID/MAX/SMART US, floor 0),
  89 re-anchored at 4.5, 93 other floors (3.0/6.0/2.5). => for EU, stop/target GEOMETRY relative to entry is the same
  as the backtest (engine l.1062-1078: entry -/+ max(sig mult, 4.5) ATR); only ATR/rr/score come from the snapshot.
- Drift confirmed [drift_age_check.py -> drift_age_output.txt]: EU decision-level |snapshot->tick| median 0.52%
  (non-zero rows 0.57%, p90 2.0%); 10.9% zero drift (snapshot fetched <1 min before entry). Snapshot age at entry:
  median 37.5 min (non-zero rows). 82 entries in 07:00 UTC bin (median 46 min in), 28 in 11:00 bin (median 149 min),
  0 in the 15:00 stub bin.
- Context for "92% > 30 min": trading_calendar l.896-905 blocks entries for avoid_opening_minutes=30 after the open
  (07:00-07:30 UTC = first half hour of the 07:00 bin) and avoid_closing_minutes=30 before close (15:00-15:30 UTC =
  the whole 15:00 stub bin). So p10 ~31 min is a rule artifact, not data latency.
- Opening/closing block confirmed in code: entry_pipeline l.509-516 -> calendar.is_safe_to_trade (trading_calendar
  l.1093+) -> is_dangerous_hour (l.896-925) for equities. The backtest engine has no time-of-day block (only holiday,
  l.716-722), so it can fill EU signals at the 15:00-bin stub close (closing auction) that live would never take.
- HOLD-TIME SUB-CLAUSE OVERSTATED [hold_by_tf.py -> hold_by_tf_output.txt]: 5.7 h median is the POOLED 892 trades and
  is > 4 h (1.4 bars), so "median ... below one 4h bar" is arithmetically wrong; p25 1.8 h is. Pool mixes 341 US 5m
  trades (median 1.9 h, 68.9% < 4h). Live 4h-timeframe trades (n=418): median 21.2 h, p25 5.8 h, 17.7% < 4h.
  EU-suffix n=249: median 23.9 h, p25 5.9 h, 13.3% < 4h; session-open hours held median 8.4 h (~2 bars), 18.5% < 4h.
- Coverage of the anchoring test: ENTRY decisions in DB start 2026-05-06T04:48 (decision-log ENTER->ENTRY fix 53b2baf),
  so the 110/110 covers 05-06..05-26 only (79 unique symbol-scan clusters; portfolios share scans; deterministic).
  Config at 581ac1d (2026-04-14) has the same EU stop_atr_minimum 4.5 in all 5 portfolios (git show OK). Old
  entry_pipeline blobs unreadable (git "mmap failed"; loose objects raise OSError 22 = OneDrive placeholders).
- NEW: FILL REGIME SWITCH. Commit 9977295 (2026-04-29 18:03 UTC, #49) msg: before it, entry_price resolved to
  signal_obj.price (bar snapshot); _resolve_entry_price (live tick) introduced there. [switch_check.py,
  switch_check_detail.py] EU fills on 04-29: 0/6 equal the live tick; each equals the price logged at an EARLIER scan
  (07:03:03 or 11:16-11:20 = 4h refresh scans), e.g. IFX.DE filled 52.80 at 07:32:59 while the live tick was 54.89
  (-3.8%, favourable stale fill), SPM.MI -2.2%, RWE.DE +0.75%, BPE.MI +1.1%. From 04-30 on, fills == live tick
  (100% on all days except 05-04 5/7). DB EU-suffix trades entered before 04-29 18:03 UTC: 126 of 249.
  => For ~half the 249 EU trades the fill was the STALE snapshot (no drift, stop/target snapshot-anchored = entry);
  for the other half the fill drifted but stop/target were re-anchored to it. The claim's conjunction "at a drifted
  price, with stop and target anchored to the bar snapshot" is false for every EU trade in one clause or the other.
  Stale-snapshot fills (up to hours old) are themselves a live-paper fidelity problem worth quantifying (lead).
- Live cycle cadence [cycle_cadence.py]: gaps between scans for 5 liquid EU symbols in session: median 4.31 min,
  p25 3.89, p75 5.23, p90 7.83 (n=7,664). "~4-5 min" confirmed.

## Verdict: WEAKENED
Confirmed (code + re-run): unified engine close-only exits (highs/lows never read, HEAD and a0cc613), entry at
closes[bar_idx]*fx with no caller shift, fixture no-exit, standard CPCV touch->fill-at-stop (CPU + GPU kernel),
staged mode uses the unified engine; EU timing numbers reproduce exactly. Wrong/overstated: (1) stop/target
anchoring (EU re-anchored at 4.5 ATR to the live entry = same geometry as the engine; pre-04-30 fills were the stale
snapshot itself); (2) hold-time sentence (median 5.7 h is > 4 h and pools 5m US trades; 4h book median 21.2 h);
(3) ">30 min into bin" is mostly the 30-min opening block; (4) drift is ~mean-zero noise (|0.52|% median, signed
mean +0.09%), not a demonstrated cost. Extra genuine gap: engine has no opening/closing time-of-day block.
- Guardrail: `git -C "<repo>" status --porcelain` -> empty (clean), run at end of this check.
