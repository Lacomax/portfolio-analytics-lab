# verify_T1_tech_yahoo_stats — adversarial verification (statistics lens)

Claim (T1_tech §7a/c/d/e): Yahoo data structurally weak for intraday research. EU '4h' bars session-anchored
(07/11/15 UTC in CEST) -> 3rd bar ~30-min stub; range 0.28-0.35x a full bar (5 EU names); median 42-62 % of the
day's volume for German names; 1/3 of EU 4h bars not 4h -> ATR ~20-25 % low (rough arithmetic). '4h' not in
yfinance 1.3.0 documented intervals. Intraday history ~60 d (<=90m) / ~730 d (1h). download() auto_adjust=True ->
daily history rewritten after every dividend. Rate limiting low: 99.7 % fill 05-21..05-27.

Scripts: C:/Users/user/AppData/Local/Temp/claude/C--Users-user-OneDrive-Dokumente-13-Claude-ai-Personal-Tradebot/20ca5cfc-99be-4486-b6ab-7a3076fe9f95/scratchpad/recon/work/verify/T1_tech/yahoo_stats/
Python: "C:/Users/user/anaconda3/envs/tradebot/python.exe" -I <script>

## Status log
- [orientation] copied stub_share.py + yahoo_staleness.py unchanged into my dir.
- Observation (not mine): repo logs/paper_trader_v4.log has 374 lines dated 2026-10-22 (last 19:41:51: "IB entry
  REJECTED: ZW-FUT ... orderId=52", "RuntimeError: exit error") -> some other agent's test run wrote into the
  production log today. Log-based counts below are restricted to May-2026 lines.
- Code facts checked: yfinance 1.3.0 history.py:44 + multi.py:55 docstrings list 1m..90m,1h,1d,5d,1wk,1mo,3mo (no 4h);
  history.py:159-164 are DEFAULT start windows only when period="max" (1m 8 d, 2m/5m/15m/30m/90m 60 d, 1h/60m 730 d);
  multi.py:40-42 download(auto_adjust=True, repair=False); hybrid_fetcher.py:424-431 passes no auto_adjust.
  Bot ATR = src/indicators/core.py:427-471 (TR with gap terms, Wilder smoothing, period 14).

## Results (incremental)

### R0 Exact re-run (stub_share.py, unchanged copy) -> stub_share.rerun.out.txt
Byte-identical to T1's stub_share.out.txt (Compare-Object empty). Ranges 0.28-0.35, German vol share 41.8-62.0 %.

### R1 History depth (history_depth.py -> history_depth.out.txt; P1 files, no network)
- 5m: 60 distinct sessions for all 113 files = 84.2 calendar days (2026-07-30 -> 10-22), P1 request period="60d".
- 1h: median 729-730 sessions = 1,051-1,094 calendar days (~2.9 yr; EU first bar 2023-12-06), request period="730d".
- 4h native: same, 729 sessions EU (~2.88 yr). Futures 724 sessions / 874 days.
=> "60 days" is 60 SESSIONS (~3 calendar months). "730 days for 1h" is 730 SESSIONS (~2.9 yr), not 2 yr:
   yfinance's period="max" default (history.py:163-164, 730 calendar days) under-fetches; Yahoo serves more with
   range="730d". T1's "1h at most 2 years" understates depth by ~45 %. ~727 sessions of native 4h exist.

### R2 Stub range ratio + volume share (stub_stats.py -> stub_stats.out.txt; 88 s; 2,000 block-bootstrap reps)
A. T1 sample (repo cache, 5 names, 20-39 days per season): point estimates reproduce exactly. 95 % CIs
   (date-block bootstrap, block 5): RM 0.21-0.40 across the 10 cells; German VS_MED cells 41.8-62.0 % with CIs
   spanning 35.4-66.0 %. Effective N per cell = 20-39 days (strong cross-name date dependence) -> the stated
   "0.28-0.35" and "42-62 %" are min-max of 10 / 6 point estimates, not intervals.
B. P1 native 4h, ~724 sessions x 136 EU names with >=100 full 3-bar days (98,279 name-days):
   - Stub bars = 31.9 % of all EU-stock 4h bars (33.1-33.3 % on 3-bar exchanges; 0 % on .OL/.AT/.LS = 8 names,
     whose 2nd bar is 2h50-3h30). "One third" OK.
   - Range ratio RM (T1 spec) pooled ALL: 0.325 [0.317,0.332]; MDR 0.297; RMED 0.300; TRM (true range) 0.301.
     The 5 claim names on 2.9 yr: RM 0.274-0.332 (inside T1's 0.28-0.35 except PHIA 0.274). By exchange: .SW
     0.235, .MI 0.278, .MC 0.283, Euronext 0.288, .DE 0.334, .L 0.415; per name 0.225 (.SW) .. 0.484 (.L).
     Brownian anchor sqrt(30/240) = 0.354 -> the stub is short, not anomalous. Year drift: 0.281 (2023) -> 0.347 (2026).
   - Volume share VS_MED (T1 spec): .DE pooled 50.5 % [49.4,51.4]; per-name .DE median 49.9 %, range 8.0-66.2 %;
     the 3 German claim names 49.5-56.9 % on 2.9 yr. NOT German-specific: .L 39.7 %, Nordic .ST/.HE 52.3 %;
     Euronext 12.5 %, .MC 11.9 %, .MI 11.5 %, .SW 7.2 %. Spec matters for pooled ALL: median 16.9 % vs mean 27.6 %.

### R3 ATR bias (atr_bias.py -> atr_bias.out.txt; 38 s) -- computed, not arithmetic
136 EU names (>=300 bars in 3-bar days), P1 native 4h, Wilder ATR(14) copied from src/indicators/core.py.
Pooled mean bias ATR_raw/ATR_ref - 1 [95 % date-block CI]; per-name medians range:
  A_hl (T1's arithmetic, H-L, stub removed from smoothing) -21.6 % [-22.0,-21.2]; names -16.6..-25.0 %
  A_tr (same with true range incl. gaps)                  -22.3 % [-22.7,-21.8]; names -17.4..-25.5 %
  B_drop (stub dropped, TR recomputed)                    -23.0 % [-23.4,-22.5]; names -18.9..-26.1 %
  C_merge (stub merged into bar 2 -> 2 bars/day)          -26.0 % [-26.4,-25.7]; names -21.3..-28.5 %
By exchange (A_tr): .L -19.6 %, .DE -21.9 %, Euronext -23.6 %, .SW -25.0 %. Year drift -25.0 % (2023) -> -21.5 % (2026).
Bot's own repo-cache frames, 5 claim names: A_tr -23.1..-26.2 %, C_merge -26.2..-29.7 %.
Gap terms make the bias ~0.7 pp LARGER, not smaller. => "roughly 20-25 % low" reproduces for A/B specs; the
merge spec gives -26 %. Definitional offset (backtest uses same bars), and the config uses the same ATR
multipliers for 5m/1h/4h symbols, so "tighter than designed" has no timeframe-specific design to compare to.

### R4 Volume denominator / attribution (vol_check.py -> vol_check.out.txt; 31 s; P1 4h+1h+1d, ~720 days/name)
Median over names of per-name daily medians:
  group     V1d/V4  stub/4h-day  stub/1d  stub share in 1h  V4s/V1hs  (V4-V1h)/V4  excess located in stub
  .DE (33)  1.114   49.9 %       44.6 %   12.0 %            7.2x      42.2 %       100 %
  .L (31)   1.262   42.2 %       30.2 %   11.1 %            6.2x      34.8 %       100 %
  Euronext  2.426   12.4 %        5.1 %   12.4 %            1.0x       0 %
  .MC/.MI/.SW  1.70-2.35  7-12 %  3-7 %   = 4h              1.0x       0 %
  Nordic(4) 1.145   57.5 %       50.5 %   57.5 %            1.0x       0 %
.DE per name: ETFs SXR8/XDWD/EXS1 8-15 %, RHM 32 %, the rest 39-66 %; claim names DHL 57.0, SAP 49.4, SIE 51.4 %.
=> T1's German number holds on 2.9 yr (denominator = sum of 4h bars). With Yahoo's 1d volume as denominator it is
   lower (.DE median 44.6 %). ~86 % of the Xetra/LSE stub volume is absent from Yahoo 1h bars (all of the 4h-vs-1h
   difference sits in the stub); on Euronext/BME/Milan/SIX the 1d volume is 1.7-2.4x the intraday sum. "Closing
   auction" is an inference (consistent with ETFs being low), not shown. Volume semantics differ by exchange AND by
   interval -> supports the "structurally weak" thesis more than T1 stated; "German-specific" framing is wrong
   (LSE 42 %, Nordic 57 %).

### R5 Log fill re-count (log_fill.py -> log_fill.out.txt; May-2026 lines only)
- "Batch fetch completed" (real network batches): n=69, fetched 5,776/5,792 (99.72 %), failed 16, cached 518,
  2026-05-21..05-27 -> T1 reproduces exactly. Scanner "Batch complete (tf)": 681 lines, 45,433/45,613 (99.6 %);
  every short line is short by exactly 2 symbols (90 lines) -> the 0.3 % gap is 2 dead tickers, not throttling.
- Rate-limit evidence: 0 lines matching backoff/rate-limit/YFRateLimit/Too Many Requests in May; the 31 '429'
  hits are millisecond/price substrings. All 81 "Rate limit backoff" warnings in the file are dated 2026-07-03
  14:18 (72; test session: "Config file not found: \nonexistent\config.yaml", "INVALID_XYZ_123") or later test
  lines -> T1's "81 backoff warnings = bot's limiter reacting to EMPTY batches" is a mis-attribution (test
  pollution), conclusion unchanged.
- Stats: 69 network batches in ~6 days while the PC was mostly in standby (T1 §6). 0 throttling events in 69
  batches -> rule-of-three 95 % upper bound ~4.3 % per batch; uninformative for a 24/7 load (~10x more batches).
- File hygiene: production log also holds 2,885 lines dated 2026-07 and 374 dated 2026-10-22 (test runs).

### R6 Code facts (verified by reading)
- yfinance 1.3.0 has no client-side interval whitelist (only history.py:161 tuple for period="max"); '4h' passes
  through to Yahoo, which serves native 4h (P1 verify_4h: 100 % identical OHLC SAP.DE/AIR.PA vs bot cache).
- download(auto_adjust=True, repair=False) multi.py:40-42; bot hybrid_fetcher.py:424-431 does not override.
  P1 §7: May-era adjusted 1d close matches today's within 1 bp for only 201/343 frames (history rewritten).
  Intraday bars are split-adjusted only, so this concerns daily research, not the live 5m/1h/4h signals.

### FINAL verdict: WEAKENED (every number reproduces; the thesis is overstated for 1h/4h price research,
### understated for volume features; rate-limit evidence fragile)
(a) Reproduced: byte-identical re-run; on ~98k name-days (2.9 yr x 136 EU names, ~50x T1's sample) with
    date-block CIs: stub range 0.30-0.33 pooled (5 claim names 0.27-0.33), stub = 31.9 % of EU-stock 4h bars,
    ATR bias -21.6/-22.3/-23.0 % [CI +-0.4 pp] under the claim's own references (gap terms make it slightly LARGER;
    -26 % if the stub is merged into a 4h30 bar) -> ATR part CONFIRMED and stronger than the arithmetic;
    .DE stub volume 49.9 % (claim names 49-57 %); fill 5,776/5,792 exactly; code facts exact.
(b) Corrections, ranked:
    1. History depth, read in calendar days as written: 5m = 60 SESSIONS = 84 days; 1h AND native 4h = ~730
       SESSIONS = ~1,060 days = ~2.9 yr (T1 notes say "1h at most 2 years"). 60m is "<=90m" but gets 730
       sessions. => 1h/4h price research on Yahoo is feasible (2.9 yr x 136 EU names); only 5m is crippled.
    2. The 30-min stub is mechanical (8.5 h session cut into 4 h buckets from the open; any vendor anchoring at
       the open does the same) -> not evidence that Yahoo data is weak. The Yahoo-specific weakness is volume
       accounting: Xetra/LSE stub volume = 6-7x the matching 1h window and 100 % of the 4h-vs-1h gap sits in the
       stub; Euronext/BME/Milan/SIX 1d volume = 1.7-2.4x the intraday sum.
    3. Rate limiting: 99.7 % = 2 dead tickers, not throttling; 0 events / 69 network batches in a mostly-standby
       window -> rule-of-three UB ~4.3 %/batch; fragile.
    4. Context, not refutation: stub volume spike also on LSE 42 %, Nordic 57 %; Xetra ETFs 8-15 %; with 1d
       volume as denominator .DE = 44.6 %. T1 notes: 81 backoff lines are test pollution; "closing auction" is
       an inference.
- git status --porcelain: empty (exit 0) at 2026-10-22 after all runs.

## Plan
1. Exact re-run of stub_share.py (repo cache, 5 names, ~59 days).
2. Day-block bootstrap CIs + alternative specs (ratio of medians, per-day ratios, TR instead of H-L,
   all EU names, P1 native 4h ~727 sessions Dec-2023..Oct-2026).
3. ATR bias: actual Wilder ATR(14) raw vs references (full-bar TR mean; stub merged; stub dropped).
4. Volume denominator: sum of 4h volumes vs 1d volume (.DE) -> is "day's volume" the real daily volume?
5. History depth from P1 index (5m/1h first bars); log fill re-count (May lines only).
