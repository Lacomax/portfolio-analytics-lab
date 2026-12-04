# verify_S2_recon_code — adversarial code-reading check of S2's scorer-input / logging / frame claims

Status: FINAL — verdict WEAKENED (reran = yes). Score inputs, timestamp and TTL code confirmed; "price = live tick" and "frame always includes the forming bar" refuted as universal statements; futures window range corrected to 45-59 NY dates.
Claim (S2_recon): logged score depends only on (fetched frame, symbol) except the CFD daily VIX z-score; logged timestamp =
save time at scan end; logged price = live tick, not bar close; live frame always includes Yahoo's forming bar and is
cached up to the TTL (4h for 4h bars); for futures Yahoo '60d' = 50-58 NY dates, not 60.
Lens: code-reading (every cited file:line + other paths: flags, modes, config overrides, callers).
Work dir: C:/Users/user/AppData/Local/Temp/claude/C--Users-user-OneDrive-Dokumente-13-Claude-ai-Personal-Tradebot/20ca5cfc-99be-4486-b6ab-7a3076fe9f95/scratchpad/recon/work/verify/S2_recon/code_claims/
Repo HEAD 39e8faf. Git note: pack-59d4866 (Apr 17) is OneDrive-dehydrated ("mmap failed"), so older blobs were read
read-only from GitHub with `gh api` (no repo state touched).

## Log
1. scanner.py (HEAD): batch path 609-760. period = "60d" for 4h/1h (line ~590). score = scorer.generate_signal(df, symbol)
   (650); signal dict from _build_signal_dict_from_obj (entry_price = signal_price = signal_obj.price = bar close);
   live tick: price = get_current_price(symbol); `if price: signal["price"] = price` (673-675). If the price fetch fails
   (None/0 and cached price > 10 min old) the dict has NO "price" key.
2. state_manager.save_signals (1160-1289): price = sig.get("price", sig.get("entry_price")) -> falls back to the BAR CLOSE
   when the live tick is missing; timestamp = sig.get("timestamp", now_iso), now_iso computed once at save start; no
   scanner path sets "timestamp" (grep). Only writer of trading.db signals = this function (signal_store.py writes
   data/signals.db, unused). SignalsRepo.save inserts the given timestamp; created_at is the DB default.
3. Commit 9977295 (2026-04-29 18:03 UTC, inside the signal window): only added signal_price to the dict; live-tick
   overwrite and logging semantics unchanged (diff fetched via gh api -> out/commit_9977295.diff).
4. Code in force during the window: save_signals byte-identical e7c80e9 (04-25) .. HEAD (gh api raw at e7c80e9, 85b4881,
   3a81e05, HEAD -> out/save_signals_*.txt, same md5). hybrid_fetcher, ohlcv_cache, cfd_scorer, unified_scorer,
   indicator_pipeline identical 85b4881 (04-28) vs HEAD modulo CRLF. price_fetcher.py last changed 2026-03-06.
   Config diff 04-28..05-27 (458ef13^..f771471): risk overrides, commissions, heartbeat path, orphan max.* blocks; no
   indicator/scoring keys. data_source.primary = "yahoo" (HybridFetcher(source from config)) -> no IBKR bars.
5. Score inputs (code): UnifiedSignalScorer.generate_signal(df, symbol) uses only df + symbol (+ static config params);
   MacroScorer returns 0 for every symbol except AUDUSD-FX (forex excluded: 0 forex rows in signals); CfdIndexScorer adds
   _get_vix_zscore() twice (score_volatility, _apply_post_composition): daily ^VIX closes via yf.download(end=UTC today,
   exclusive), module cache 900 s, stale/0.0 value on fetch failure. Score never mutated after the scorer (grep).
   Indicator cache key = hash(symbol, len, last idx, first close, last close) -> theoretical stale-indicator collision.
   Empirical (sig_checks.py, key_volume.py; all 761,564 rows): within constant (symbol, stop, target, bar close, ATR, ER,
   volume_mult) keys, score never varies for non-CFD except 3 futures runs with spread <= 0.087 pts; CFD: 170 runs
   vary, changes at 00 UTC in 154/178 cases (daily VIX roll). => CONFIRMED.
6. Timestamp: 8,075 distinct timestamps, 0 (timestamp, symbol) duplicates, created_at - timestamp p50 0.23 s,
   max 13.3 s => one save-time per scan. CONFIRMED.
7. Price (price_fallback.py): PriceFetcher.get_price returns None when the last Yahoo 1m bar's exchange-local date
   < UTC today (price_fetcher.py:155) or on error/timeout; scanner sets "price" only `if price:` (scanner.py:674);
   save_signals then logs entry_price = BAR CLOSE (state_manager.py:1214). Data: logged price == bar close on
   255,950 / 761,564 rows = 33.6%; on rows flagged by the guard model (UTC weekend or exchange-local date < UTC date)
   97.5% vs 18.4% unflagged; futures weekdays by UTC hour: 00h 89%, 01-03h 100%, 04h 44%, midday ~10%. Entry-eligible-
   like rows (GOOD+, |score|>=40): 30.0% (futures 51%). _resolve_entry_price uses the same fallback -> 47/265 matched
   USD entries were filled at the bar close (entry_fallback.py). => "logged price is the live tick" REFUTED for ~1/3.
8. Forming bar (forming_absent.py on S2's runs/rows): code removes zero-volume rows if < 30% of window and >10%
   outliers (hybrid_fetcher.py:988-1030) plus batch dropna (573). Asian 1h, first local session hour: 4,523/4,554
   identified frames (99.3%) end in the PREVIOUS session (opening bar absent; final opening-bar volume 0 on 92-100% of
   days per P1). Weekday 'complete' runs starting after a newer bar had begun: EU 2,818 runs/121,458 rows (median 4.75
   min into the new bar -> fetched before Yahoo published it, then frozen for the 4h TTL). => "always includes the
   forming bar" REFUTED as stated; the code never deliberately drops it, but cleaning + fetch-before-publication +
   TTL freeze mean ~38% of 1h/4h rows (S2's own complete frames) carry no forming bar.
9. TTL: TTL_MAP 4h=14,400 s, 1h=3,600 s (ohlcv_cache.py:21-27), mtime-based get(); batch and single fetch both read
   it; no stale-beyond-TTL fallback in the fetcher. Cache key ignores period: only other 1h writer in the daemon is
   exit_pipeline.py:1308 (period 5d, GLD/SMH/XBI only, not 1h/4h-scanned). CONFIRMED.
10. Window (peek_window.py re-run identical; window_alt.py on all 225 final frames): 6E frame starts 03-17 00:00 NY,
   60-NY-date window would start 03-15 (reproduced). 41/43 final futures frames (40 FUTURES + MET) start on NY date
   Tue 03-17 (36 at exactly 00:00 NY; CC/KC/SB 04:00, HE/LE 08:00 = their first session bar): a fixed cut 71 days /
   50 NY weekdays before the 05-27 fetch, independent of bar count (97-304 bars); NY dates with bars range 45 (CT, CC),
   49 (HE, LE), 50 (KC, SB), 57 (energy), 58 (most), 59 (ZN, ZB, GC, HG, MGC, 10Y, ZC, ZW, ZS); FESX 60 (Eurex, like EU
   stocks: 60 local sessions), VX 55 (from 03-05). EU 4h median 60 local dates, CFD 60, Asian 1h 59 (52-60).
   => "50-58 NY dates" WEAKENED (directionally right, range wrong at both ends; rule = fixed NY-midnight cut).
11. Scan latency (scan_latency.py on logs/paper_trader_v4.log, read-only; covers 05-21 19:15 -> 05-27 04:47 UTC only,
   asctime = CEST, verified: log 'Scan complete' 21:19:38,581 CEST == DB timestamp 19:19:38.583869Z; rotated logs .1-.3
   are OneDrive-dehydrated, not read): 468 scans; scan start -> save median 1.29 min, p90 2.56; 4h download end -> save
   median 2.60, p90 5.68 min (22 scans). One scan on 05-26 ran 6h16m (start 10:46 UTC on frames fetched 08:30 UTC,
   saved 17:02:53 UTC) -> the logged timestamp can lag the frame fetch by hours. Implication for S2: its "fetched ~7 min
   after the bar ended -> Yahoo publication delay" (EU late bars) is measured at save time and includes ~1-6 min of scan
   latency; publication delay vs scan latency are not separated (fragility, not a reversal).
12. TTL in behaviour (ttl_behaviour.py): frame-key runs inside market hours lasting > TTL+10 min: EU 46/7,113 same-day
   runs (05-14 Ascension holiday 17, dead ROG.SW feed 12, others); Asian 22/1,759 (18 on 05-06, a TSE holiday); futures
   72/3,531 (05-26 hung scan 39, HE/LE closed hours 25). Not cache overruns: refetches returned identical data (holidays,
   stale Yahoo feeds — e.g. RHM.DE 05-11..05-13 scored all day on a frame ending at the 05-08 07:00 bar, lag 4,085-6,965
   min per S2 runs) or one scan hung. => TTL CONFIRMED for the cache; frame CONTENT age at the logged timestamp is not
   bounded by the TTL (S2 already classifies these as complete_stale, 1.5% of rows).
13. Window rule on a second fetch date: ZF-FUT/ZT-FUT 4h frames written 2026-04-17 09:20 UTC start 2026-02-05 05:00 UTC =
   00:00 New York, again 71 days before the fetch date (305-306 bars). Same fixed-cut rule; only 2 fetch dates observed.
14. Entry side check split by 9977295 (entry_pipeline started preferring the live tick at 2026-04-29 18:03 UTC; daemon
   restart time unknown): before 16/16 matched USD entries at bar close (by design); after 31/249, and all 31 had the
   logged price = bar close too (live tick missing). Outside this claim; small N; not tested further.

## Verdict per part
| part | status | evidence |
|---|---|---|
| score = f(frame, symbol) + CFD daily VIX z | CONFIRMED | code 5; data: 0 non-CFD variation once volume is in the key except 3 futures runs <= 0.087 pts; CFD jumps at 00 UTC 154/178 |
| timestamp = save time at scan end | CONFIRMED | code 2/4; 8,075 timestamps, 0 dup (ts, symbol); log==DB to the ms; lags fetch by scan duration (median ~1.3-2.6 min, max 6h16m) |
| price = live tick, not bar close | REFUTED (as universal) | code 7; >= 18.7% of rows certainly bar close (guard-flagged & equal: ~142.7K), <= 33.6% (all equal rows); futures 01-03 UTC 100% |
| frame always includes Yahoo's forming bar | REFUTED (as stated) | S2's own complete frames 38.3% of rows; zero-volume cleaning removes the forming opening bar (Asian first hour 99.3% of frames end in the previous session); batch dropna |
| cached up to TTL (4h for 4h) | CONFIRMED (code); content age not bounded | items 9, 12 |
| futures '60d' = 50-58 NY dates | WEAKENED | 45-59 NY dates (60 for FESX/Eurex); rule = fixed cut at NY midnight 71 days before fetch (2 fetch dates) |

## Reproduce (cwd = work dir code_claims; tradebot python, -I)
peek_window_orig.py (byte-identical copy of S2's; out/peek_window_orig.txt), window_alt.py (out/window_alt.txt/.csv),
sig_checks.py, key_volume.py, price_fallback.py, entry_fallback.py, forming_absent.py, ttl_behaviour.py, scan_latency.py
(each writes out/<name>.txt). No sampling: all 761,564 signals rows, all 225 final frames, all 468 logged scans in the
current log (older rotated logs unreadable: OneDrive-dehydrated).
