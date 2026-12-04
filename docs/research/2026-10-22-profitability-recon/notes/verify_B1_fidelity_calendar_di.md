# verify_B1_fidelity_calendar_di — adversarial check of the B1 calendar-exit claim (data-integrity lens)

Status: FINAL. Verdict: WEAKENED (directionally right; $ magnitude FX-inflated, CI too narrow, selection near-total).
Claim: no backtest engine models FRIDAY/EOD forced closes; 255/892 live trades (28.6%, 14 label variants) were
FRIDAY_CLOSE/EOD_CLOSE; they netted -4,439.5 (54.6% of total net), mean -17.41 $/trade, 95% CI [-23.63, -11.56]
(symbol x exit-day cluster bootstrap); not causal because EOD closes partly select losers by rule.

Work dir (my copies + new scripts): C:/Users/user/AppData/Local/Temp/claude/C--Users-user-OneDrive-Dokumente-13-Claude-ai-Personal-Tradebot/20ca5cfc-99be-4486-b6ab-7a3076fe9f95/scratchpad/recon/work/verify/B1_fidelity/calendar_di/
(separate subfolder because another verifier uses work/verify/B1_fidelity/ for the cost claim)
Python: "C:/Users/user/anaconda3/envs/tradebot/python.exe" -I <script>; DB opened ?mode=ro.

## Step 1 — re-run as cited
`python -I q_calendar_exits.py` (unchanged copy) -> output q_calendar_exits_rerun.txt:
255/892 (28.6%), 14 variants, gross -2,729.8, fees 1,709.7, net -4,439.5 (54.6% of -8,132.8), mean -17.41,
CI [-23.63, -11.56], 137 clusters. REPRODUCED EXACTLY.

## Step 2 — code part
- grep -i "friday|EOD|weekend|overnight|weekday()|is_market_open|should_close_for_eod|close_window" backtests/*.py:
  only docstrings (unified_engine l.7 "EOD close (market-hours-aware)"; backtest_production_v2 l.35 "EOD_CLOSE:
  Market-aware exit before close"), a DEAD helper backtest_production_v2._get_market_for_symbol (l.165; zero callers
  repo-wide), an UNUSED flag MarketParams.eod_close (market_params.py l.72, set per market, never read anywhere),
  CPCV weekend entry blocking (cpcv_parameter_optimizer l.1084-1117, l.1468) and its docstring l.1935 "session times
  not tracked". Exit reasons each engine can emit: unified_engine {TRAILING_STOP, END_OF_PERIOD, PARTIAL_PROFIT +
  evaluate_exit's STOP_LOSS/TARGET/TIME_EXIT}; cpcv_parameter_optimizer {stop, breakeven_stop, trailing, target,
  end_of_fold}; backtest_production_v2 {STOP_LOSS, TARGET, TIME_EXIT, PARTIAL_PROFIT}; src/core/exit_engine none
  calendar. scripts/strategy_backtester.py is a crypto-only toy (no calendar relevance). CODE CLAIM CONFIRMED.
- Live: exit_pipeline.update_position l.757-800 (HEAD 39e8faf). EOD close only if _should_hold_overnight() is False:
  Mon-Thu hold unless unrealised loss < -2% (protective_close_loss_pct) or VIX > 30 (VIX getter failure = 35,
  fail-close); Friday: FRIDAY_CLOSE unconditional once local time >= close time.
- Side finding (live bug, not in claim): is_friday_close_window(symbol, config=oh_cfg["stocks"]) then reads
  config.get("stocks", {}).get("friday_close_times") -> double "stocks" nesting -> always the 15:30 default. Config's
  EU 17:00 / UK 16:00 never applied; data agree: every FRIDAY_CLOSE label says "after 15:30" and exits at 15:30-15:41
  local in every region.
- Fixture re-run: `PYTHONDONTWRITEBYTECODE=1 python -B -I fixture_unified_engine.py` -> fixture_rerun.txt: SAP.DE long
  entered Thu 2026-05-07 15:00 UTC, held through Fri 07/11/15 UTC bars (live FRIDAY_CLOSE window opens 13:30 UTC),
  exits Mon 15:00 END_OF_PERIOD (data end) for CON and CARVER; short fixture -> 0 trades. REPRODUCED.

## Step 3 — data-integrity checks (v_calendar_di.py -> v_calendar_di_output.txt; v_calendar_di_b.py; v_calendar_di_c.py)
1. Labels: 25 raw labels; LIKE '%FRIDAY%' OR '%EOD%' == normalised base label in {FRIDAY_CLOSE, EOD_CLOSE} on all 892
   rows (173 + 82 = 255, 14 variants). Only other *CLOSE* label is RECONCILE_CLOSE (11, not calendar). 208/892 = 23.3%
   for the top-5 labels, so the "~23%" explanation holds. Cross-check vs independently written EXIT decisions
   (decisions_events, +-5 s, same portfolio+symbol): 598/598 post-04-28 trades matched; calendar flag agrees 145/145,
   0 base-label mismatches. Pre-04-28 (110 calendar trades) not cross-checkable.
2. Duplicates: 0 on (portfolio,symbol,entry_ts,exit_ts), (portfolio,symbol,exit_ts), (portfolio,symbol,entry_ts),
   (symbol,entry_ts,exit_ts,shares,entry_price). pnl_net == gross - fees exactly. All ts end +00:00.
3. Timezone/weekday: all 173 FRIDAY_CLOSE exits are on local Friday, 15:30-15:41 local, none after close; 6 Fridays
   (04-17 27, 04-24 37, 05-01 22, 05-08 13, 05-15 35, 05-22 39). 05-01 (EU holiday): only AU/UK/US labels -> no stale
   holiday closes. EOD_CLOSE local times sit inside the pre-close window per label (EU 17:15-17:29 Berlin, NO 16:07-16:17,
   US 15:48-15:54 NY, UK 16:19, JP 14:45 JST, AU 15:52) EXCEPT 12/82 at/after local close, all before fix 5a96431
   (2026-04-30 06:44 UTC, "calendar fired EOD after close ... at the stale last-session price"): 9 "Market closed (US)"
   at 20:02/17:06 NY, 3 "Market closed (EU)" at 17:51/19:13 Berlin. Their net is only -103.2 -> not material in $.
4. FX MISLABEL (material): 33 of the 255 calendar trades are native currency booked as USD at fx 1.0 (P2 flag;
   fx_observed = 1.0): NOK 19 (AUTO.OL/VAR.OL; net -1,067.4), SEK 1 (-25.0), EUR 13 (-370.8). NOK/SEK amounts are ~10x
   too large in USD. "EOD_CLOSE (NO closes 16:20)" alone = -925.9 = 21% of the calendar net. FX-corrected (NOK/SEK at
   0.085-0.105 USD, EUR at 6E=F window mean 1.1712): calendar net -3,503..-3,525 (fees scaled) or -3,758 (fees left as
   recorded); total -7,182..-7,588; share 48.8-49.5%; mean -13.7..-14.7 $/trade. Excluding the 91 native-booked rows:
   calendar 222/801 = 27.7% of trades, net -2,976.2 = 51.0% of -5,841.4, mean -13.41.
5. Cluster definition: original symbol x UTC-exit-day (137 clusters) reproduced [-23.46, -11.63] (my vectorised
   bootstrap, seed 3). By exit day (24 clusters, captures same-day market shocks across symbols): [-34.39, -6.89];
   ISO week (6): [-23.76, -5.37] (too few clusters, unreliable); symbol (91): [-24.68, -10.37]; P2 cluster_id (184):
   [-22.77, -12.09]. FX-corrected mean -13.78, day clusters [-26.82, -4.96]. Sign robust; width ~2x with day clusters.
6. Composition (decisive for interpretation): EOD_CLOSE 82 trades = -3,493.6 net = 78.7% of the calendar loss
   (FX-corr -2,715); FRIDAY_CLOSE 173 trades: gross +202.5 (93/173 gross-positive), fees 1,148.4, net -945.9
   (FX-corr -799). FX-free: FRIDAY ret_gross +0.255%/trade [-0.34, +0.91], ret_net -0.38% [-1.16, +0.53] (6 day
   clusters); EOD ret_gross -2.74% [-3.51, -1.78]; non-calendar ret_net -0.32% [-0.80, +0.06].
   $ day-cluster: FRIDAY -5.47 [-15.15, +6.08] (not different from 0); EOD -42.60 [-52.48, -30.42].
7. Rule selection is near-total, not "partial": of 76 Mon-Thu EOD closes, 68 had direction-adjusted return at exit
   < -2% (the protective_close_loss_pct rule; median -2.93%), the other 8 are all the pre-fix stale "Market closed
   (US)" closes; the remaining 6 EOD closes are JP on Fridays (TSE closes before the 15:30 Friday window, so they are
   de-facto unconditional Friday closes). VIX column in snapshots is NULL everywhere -> VIX>30 branch unverifiable,
   but not needed to explain any row.
8. Ledger scope: partial legs are not in trades; 10 partial legs (est. +138.9 gross, unvalidated) belong to
   positions later FRIDAY_CLOSEd (P2 partial_legs). Survivorship: 19 positions open at shutdown are excluded (entered
   05-26, held overnight, i.e. passed the hold test). Neither changes the picture.
9. Provenance: backfill (05-06 cutover) 149/476 calendar, net EOD -2,679.5 / FRIDAY +251.5; live inserts 106/416,
   EOD -814.0 / FRIDAY -1,197.4. Labels identical in both (no enum-prefix variants among calendar labels).
10. Historical code (Feb validation versions): `git show <c>:backtests/unified_engine.py` worked for a0cc613
    (2026-02-23), 1275910 and 0199e52 (copies in calendar_di/unified_engine_<c>.py): only docstring l.7 "EOD close
    (market-hours-aware)" + weekend entry skip; exit reasons TRAILING_STOP/END_OF_PERIOD/PARTIAL_PROFIT only. At
    a0cc613 and 1275910: backtest_production_v2 calendar refs = docstring l.35 only, _get_market_for_symbol defined
    but never called; market_params eod_close flag defined (l.81) but never read in any backtests/*.py;
    cpcv_parameter_optimizer, cpcv_multi_portfolio, src/core/exit_engine: 0 calendar-exit refs. CONFIRMED for Feb too.

## Caveats on my own numbers
- FRIDAY_CLOSE subset sits on 6 Fridays only: its CIs (ret_gross [-0.34, +0.91], $ [-15.15, +6.08]) rest on 6 day
  clusters -> insufficient evidence either way; read "+202.5 gross" as a point estimate, i.e. NO DETECTABLE gross loss,
  not "gross-positive".
- FX basis is mixed: native-booked EUR rows corrected at true 1.1712 while the 95 static-converted EUR calendar rows
  stay at the bot's 1.08 (they are ~8% understated vs true FX too; correcting them would make losses slightly larger).
  Using 1.08 for the native EUR rows instead changes the calendar total by ~$34. NOK/SEK at a 0.085-0.105 bracket
  (no NOK/SEK series in the shared cache); result insensitive (+-$11).
- Bootstrap: 4,000 reps, seed 3, vectorised (draws differ from the original script; symbol-day CI matches to ~0.2).

## Corrected claim (most defensible numbers first)
No backtest engine (unified_engine, backtest_production_v2, CPCV standard/staged; HEAD and Feb versions a0cc613/
1275910) emits FRIDAY/EOD exits (docstrings, a dead helper and an unread MarketParams.eod_close flag only). Live,
255/892 trades (28.6%: 173 FRIDAY_CLOSE + 82 EOD_CLOSE) ended on a calendar rule; labels, duplicates and local
weekday/time all check out (12 pre-04-30 EOD closes fired after the close at stale prices, -$103). Their recorded net
-4,439.5 (54.6%) is inflated by 20 NOK/SEK rows booked as USD at fx 1.0 (~10x): FX-corrected about -3,500 to -3,760
= ~49% of the corrected total, mean ~ -13.8 $/trade, 95% CI about [-26.8, -5.0] with exit-day clusters (24; the
symbol-day CI ignores same-day cross-symbol shocks). 79% of that loss is EOD_CLOSE, which is almost entirely
rule-selected (68/76 Mon-Thu EOD closes were already < -2%, the other 8 stale pre-fix closes), so it measures the
protective-close selection, not a cost of calendar exits. The unconditional FRIDAY_CLOSE subset shows no detectable
gross loss (+202.5 gross on 6 Fridays, CI spans 0) and is net -946 through fees (1,148).

Side finding (outside the claim, verified in code and data): Friday close fires at 15:30 local in every market
because is_friday_close_window() re-reads ["stocks"] on an already-unwrapped dict, so config friday_close_times
(EU 17:00, UK 16:00) are never used.

## Files
work/verify/B1_fidelity/calendar_di/: q_calendar_exits.py (+ q_calendar_exits_rerun.txt), fixture_unified_engine.py
(+ fixture_rerun.txt), v_calendar_di.py (+ v_calendar_di_output.txt), v_calendar_di_b.py (+ v_calendar_di_b_output.txt),
v_calendar_di_c.py (+ v_calendar_di_c_output.txt), unified_engine_{a0cc613,0199e52,1275910}.py (git show copies).
- Final git status --porcelain: empty (clean) at 19:35 UTC.
