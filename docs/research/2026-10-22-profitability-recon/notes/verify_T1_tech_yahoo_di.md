# Verify T1_tech — "Yahoo data is structurally weak for intraday research" (data-integrity lens)

Verifier: verify/T1_tech/yahoo_di. Date 2026-10-22. Read-only on repo (cache parquet + logs read only).
Scripts + outputs: `C:/Users/user/AppData/Local/Temp/claude/C--Users-user-OneDrive-Dokumente-13-Claude-ai-Personal-Tradebot/20ca5cfc-99be-4486-b6ab-7a3076fe9f95/scratchpad/recon/work/verify/T1_tech/yahoo_di/`
Python: `"C:/Users/user/anaconda3/envs/tradebot/python.exe" -I <script>`

## Verdict: CONFIRMED (re-executed), with small precision notes; one error found in T1's *supporting* notes (not in the claim)

## Scope to carry forward (so the headline is not over-generalized)
- Hard Yahoo limit = 5m only: 60 sessions (~84 calendar days); misses the 2026-04-15..05-27 trade window.
- 1h/4h depth = ~730 sessions = ~2.9 calendar years (from 2023-12), not 2 years. history.py:159-164 are only
  `period="max"` defaults; the actual cap is Yahoo server-side.
- The stub/ATR bias comes from using NATIVE 4h on an 8.5h session; avoidable within Yahoo (drop/merge the stub, or
  rebuild 4h from 1h: exact except the .DE/.L last bucket, where 1h lacks the closing auction, per P1). .OL/.LS/.AT have
  2 bars/day.
- auto_adjust=True is an overridable default (P1 used auto_adjust=False + close_raw). Splits rewrite history regardless.
  Intraday bars are split-adjusted only.
- Volume spike every 3rd bar: .DE/.L/.HE/.ST only.
- Rate-limit evidence is thin: ~1.5 active days (05-22 holds 52/69 batches).

## What I ran
1. `stub_share.py`, `yahoo_staleness.py` copied unchanged from work/T1_tech and re-run -> outputs byte-identical to the originals
   (`stub_share.rerun.txt`, `yahoo_staleness.rerun.txt`; `diff` = identical).
2. `v1_cache_integrity.py` — integrity of the 5 cache frames (repo `data/ohlcv_cache/{sym}_4h.parquet`, read-only).
3. `v2_stub_atr_all_eu.py` — stub metrics + ATR bias measured DIRECTLY on P1 native Yahoo 4h for all 144 EU 4h symbols,
   two windows: BOT = 2026-03-02..05-26 (same span as the bot cache) and FULL = 2023-12..2026-10-21 (~730 sessions);
   volume cross-checked against Yahoo 1d volume. Output `v2_stub_atr_all_eu.out.txt`, per-symbol `v2_stub_atr_all_eu.csv`.
4. `v3_autoadjust_rewrite.py` — empirical test of "daily history rewritten after dividends": bot's own 1d/4h cache
   (fetched <= 2026-05-27, P1 copy in OHLCV/live_snapshot) vs P1 fresh download (2026-10-22) on common dates <= 05-20.
   (First version had MY tz bug: bot 1d index is exchange-local midnight, `tz_convert(None)` shifted EU/Asia by a day;
   fixed with `tz_localize(None)`; output file holds the fixed run.)
5. grep/awk on `logs/paper_trader_v4.log` (batch summaries, rate-limit text, per-date line counts).
6. Code: yfinance 1.3.0 `scrapers/history.py:44-45, 155-167`, `multi.py:40-42`; repo `src/indicators/core.py:427-470`
   (Wilder ATR), `src/paper_trading/scanner.py:314,361-363,658` (`signal["atr"] = atr_scalar(df,14)` on the symbol's timeframe df).

## Results, claim by claim
| Sub-claim | Result | Evidence |
|---|---|---|
| EU 4h bars session-anchored 07/11/15 UTC (CEST) | CONFIRMED | cache index tz=UTC, 0 duplicates, monotonic, 0 NaN; local starts 09:00/13:00/17:00 for DHL/SAP/SIE/SAN/PHIA; only partial day = 2026-05-27 (excluded by 3-bar filter); SAP.DE has 2 holes (04-17, 05-19). LSE 08/12/16 local and Helsinki 10/14/18 local are also 07/11/15 UTC in summer |
| 3rd bar is a ~30-min stub | CONFIRMED for 136/144 EU symbols | 8 symbols (.OL x5, .LS x2, .AT x1) have 2 bars/day (no 30-min stub; 2nd bar ~3-4.5h, also not 4h) |
| stub range 0.28-0.35x full bar (5 names) | CONFIRMED | cache re-run identical (0.28-0.35); native FULL window 0.27-0.33; all 136 EU: median 0.335 (BOT) / 0.305 (FULL), p10-p90 0.28-0.48 / 0.26-0.42; .L higher (0.41-0.47), .SW lower (0.24-0.26). Median-based and stub-vs-afternoon-bar variants: 0.28-0.38 for the 5 names |
| stub carries median 42-62 % of day volume (German names) | CONFIRMED | cache: 41.8-62.0 %; native FULL, all 33 .DE: median 49.9 %. Against Yahoo **1d** volume: .DE stub = 45-48 % of daily volume; .DE 4h bars sum to ~0.90 of 1d volume |
| one third of EU 4h bars are not 4h | CONFIRMED | 32.1 % (BOT) / 31.9 % (FULL) of all EU 4h bars are stubs |
| ATR biased ~20-25 % low (rough arithmetic) | CONFIRMED by direct computation | bot-identical Wilder ATR(14) incl. gap terms, all 136 3-bar EU symbols: ATR(actual)/ATR(stubs dropped) median 0.757 (BOT) / 0.764 (FULL) = -24 %, p10-p90 -20..-26 %; vs stub merged into previous bar: 0.728 / 0.734 = -27 %; mean TR all/non-stub 0.767. The bot's stop ATR is this ATR (`scanner.py` -> `atr_scalar` on the 4h df) |
| '4h' not in yfinance 1.3.0 documented intervals | CONFIRMED | history.py:44 and multi.py:55 list 1m..3mo without 4h; no '4h' token anywhere in yfinance .py (only protobuf bytes). Yahoo serves native 4h anyway (P1) |
| ~60 d for <=90m, ~730 d for 1h | CONFIRMED with precision note | history.py:159-164 are `period="max"` default starts (1m=8 d, 2m-90m=60 d, 1h/60m=730 d), not enforcement. Server-side (P1 files): 5m = 60 **sessions** = 84 calendar days (AAPL 2026-07-30..10-22); 1h/4h = ~730 sessions = ~1,050 calendar days (~2.9 years, from 2023-12). So "730 d" means ~2.9 calendar years, not 2 (T1 notes say "1h at most 2 years": understated) |
| live US 5m cannot be backtested beyond ~60 d on Yahoo | CONFIRMED | 5m covers 60 sessions only; does not reach the 2026-04-15..05-27 trade window (P1) |
| download() auto_adjust=True -> daily history rewritten after dividends | CONFIRMED (code + empirical) | multi.py:41 `auto_adjust=True`; bot (hybrid_fetcher) does not override. Empirical: 138/341 daily series rescaled between May cache and Oct download, 133 of them by a factor constant across all dates (CV<0.1 %) = back-adjustment signature; median -1.05 % (IQR -1.98..-0.28 %); e.g. SAB.MC x0.855, VOW3.DE x0.9375, AGN.AS x0.946. Intraday 4h: 0/196 rescaled except TIT.MI x10 (reverse split) -> intraday is split-only, not dividend-adjusted. Note: splits rewrite history even with auto_adjust=False (KLAC x0.1, CRWD x0.25, 8035.T x0.193, TIT.MI x10) |
| rate limiting low, 99.7 % fill 05-21..05-27 | CONFIRMED (reproduced exactly) | 69 "Batch fetch completed" lines = 5,776/5,792 = 99.72 %; per-timeframe "Batch complete (tf)" lines: 681 batches, 45,433/45,613 = 99.61 %; 83 failures = "EMPTY for 2 Yahoo symbols"; 0 "Rate limit backoff", 0 429/YFRateLimitError text in May lines |

## Data-integrity findings beyond the claim
1. **Time-window error in T1's supporting notes (section 7d):** the 81 "Rate limit backoff" warnings are NOT from the May
   production window. All 81 are dated 2026-07-03 (72) and 2026-10-22 (9). Those dates are pytest runs writing into
   `logs/paper_trader_v4.log` (fixture lines "Empty info for INVALID_XYZ_123", "Sector regime check error for AAPL: sector crash",
   "LIVE TRADING MODE"). Lines per date: 05-21..05-27 = 16,248; 07-03 = 2,885; 10-22 = 374 (written today 19:40-19:41 local by a test run
   that PREDATES this recon: earliest recon artifact notes/00_db_schema.txt is 20:39 local; origin unknown). The production log is polluted by test output: any log-based count must filter by date.
   Effect on the claim: none (rate limiting in production is even lower: zero backoffs).
2. **Volume semantics differ by exchange:** on .PA/.AS/.MC/.MI/.SW (68 symbols) the three 4h bars sum to only 39-59 %
   (exchange medians) of Yahoo's own 1d volume, and the stub carries only 7-13 % of the 4h-day volume. On .DE/.L/.HE/.ST the
   4h bars sum to 79-90 % of 1d and the stub carries 42-58 %. So the "structural volume spike every 3rd bar" (T1 consequence)
   holds for .DE/.L/.HE/.ST only; elsewhere Yahoo intraday volume is structurally incomplete vs daily (cause not determined:
   closing auction and/or off-book prints; P1 independently found the .DE/.L closing auction in native 4h/1d but not in 1h).
3. Intraday (split-only) and daily (split+dividend-adjusted) Yahoo levels diverge by the cumulative dividend factor; research
   mixing them must reconcile (P1 already notes this).

## Not verified
- Rotated logs `paper_trader_v4.log.1-.3` (May 14-21): OneDrive cloud-only placeholders (attributes OFFLINE|RECALL_ON_DATA_ACCESS,
  0x401620); not hydrated on purpose. Fill rate outside 05-21..05-27 unknown. Within the window, 05-22 holds 52/69 (and 508/681)
  batches: effectively ~1.5 active days (bot mostly in standby per T1 section 6).
- Whether "every" dividend triggers the rewrite was not tested event by event (5-month window evidence only).
- Real-world closing-auction share (no external source consulted).

## Guardrail
git status --porcelain: see final line appended below.

- `git -C <repo> status --porcelain` (2026-10-22, end of verification): porcelain output EMPTY, exit 0.
