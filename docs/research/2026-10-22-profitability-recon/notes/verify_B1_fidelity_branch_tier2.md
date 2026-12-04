# verify_B1_fidelity_branch_tier2 — adversarial check of B1 "Tier-2 / branch status" claim

Lens: code-reading + re-executed git. Repo HEAD 39e8faf (main). Read-only git only.
Work dir: C:/Users/user/AppData/Local/Temp/claude/C--Users-user-OneDrive-Dokumente-13-Claude-ai-Personal-Tradebot/20ca5cfc-99be-4486-b6ab-7a3076fe9f95/scratchpad/recon/work/verify/B1_fidelity/

## Sub-claim 1: branch not ancestor, content in main via #65 (diff empty)
Ran:
- `git merge-base --is-ancestor origin/fix/backtest-engine-fidelity-gaps main` -> exit 1 (NOT ancestor). CONFIRMED.
- merge-base = a09194e (#60). Branch = 2 commits: bd6b6c9 (backtest_production_v2.py `is_crypto` import fix,
  v3.137.3) + 3e88376 (unified_engine.py + market_params.py, v3.137.4). `git diff-tree -r --name-status a09194e
  origin/fix/backtest-engine-fidelity-gaps` -> 4 files: backtest_production_v2.py, market_params.py,
  unified_engine.py, docs/CHANGELOG.md.
- `git diff --stat origin/fix/backtest-engine-fidelity-gaps main -- backtests/unified_engine.py backtests/market_params.py`
  -> empty, exit 0. Also empty for backtest_production_v2.py.
- Blob hashes (git rev-parse <rev>:<path>) identical branch == main == 205f6fd for unified_engine.py (82b3ede),
  market_params.py (ed45ed7), backtest_production_v2.py (9f4adf5).
- NUANCE: content arrived via TWO squash PRs, not one: bd6b6c9 -> 14a68f5 (#64, "replace banned is_crypto
  import", backtest_production_v2.py) and 3e88376 -> 205f6fd (#65). 205f6fd touches only market_params.py,
  unified_engine.py, CHANGELOG.md. So "in main via #65" is incomplete; "fixed only 3 things" omits the #64 fix
  (backtest_production_v2.py was un-importable since v3.71.0 — ImportError at module load).

## Sub-claim 2: #65 fixed only daily-loss CB per portfolio, initial-capital DD, holidays
- `git show 205f6fd -- backtests/unified_engine.py backtests/market_params.py`: exactly (a) SimConfig.cb_daily_loss_pct
  -2 -> -3 + cb_daily_loss_pct_overrides {HYBRID,CARVER,MAX: -5}, (b) DD anchored on initial_capital with realized
  pnl - fees, (c) `_is_exchange_holiday` entry gate (non-crypto). Nothing on EOD/Friday exits, fills, forming bar.
  CONFIRMED for #65. For the BRANCH as a whole, "only" omits bd6b6c9/#64 (backtest_production_v2.py import fix).

## Sub-claim 3: Tier-2 items not implemented (code at HEAD 39e8faf)
- Commits after v3.141.0 (5a02715): 6ea66d1 (docs + pyproject), 31a8d39 (.gitignore), 39e8faf (.gitignore, CLAUDE.md,
  2 new docs .txt). No code. `git diff-tree -r --name-status --no-commit-id <c>` for each.
- `git log -3 -- backtests/unified_engine.py` -> 205f6fd is newest. Blob main == 205f6fd (82b3ede).
- scanner.py last touched 2026-05-13 (f00d5d5 STALE_GEOM drop at live tick; 0a877be unsizeable drop) — neither is a
  forming-bar drop. Scanner l.637-650: df from fetch_batch -> validator -> scorer.generate_signal(df) with no last-row
  drop. hybrid_fetcher.fetch_batch (l.367-600): yf.download -> dropna -> _clean_bad_ticks -> cache; no last-bar drop.
  Only incidental: _clean_bad_ticks removes zero-volume bars when <30% of bars are zero-volume (l.986-995), which
  would drop a forming bar only if its volume is exactly 0. Grep src/ for iloc[:-1]/head(-1)/incomplete -> nothing
  but scanner l.893 comment (UI flag path). FORMING-BAR DROP: NOT IMPLEMENTED — CONFIRMED.
- Backtest EOD/fill: unified_engine never reads .highs/.lows (grep -> 0 hits); exits at sym_data.closes[bar_idx]
  (l.372, l.445) through evaluate_exit (src/core/exit_engine.py l.45+, no calendar/EOD/Friday logic). Docstrings claim
  EOD (unified_engine l.7, backtest_production_v2 l.35) but: MarketParams.eod_close (market_params l.72) is set per
  market and NEVER read; backtest_production_v2._get_market_for_symbol (l.165, "for EOD close timing") is NEVER
  called; backtest_production_v2 only runs run_unified() -> UnifiedSimulator. cpcv_parameter_optimizer docstring
  l.1935 "session times not tracked". No flag/mode/config can enable EOD exits. NOT IMPLEMENTED — CONFIRMED.
- Friday entry gate: the Tier-2 gate is not implemented, BUT a Friday-afternoon entry block already exists and was
  live throughout the post-mortem window: trading_calendar.is_dangerous_hour l.932-937 (Friday, t >= close-2h ->
  "Friday afternoon - weekend risk") <- is_safe_to_trade l.1130 <- entry_pipeline._io_checks_sector_calendar l.511,
  called by can_enter_conservative/hybrid/smart/carver/max (l.543/579/617/654/690); equity-like only (stocks +
  leveraged ETFs; futures/CFD/forex exempt). Present at 1275910 (2026-02-22), a0cc613, 6790a72 (2026-05-21) and HEAD.
  So the claim is right about the Tier-2 item, but "no Friday entry gate" would be wrong; the Tier-2 gate would be
  an extension of an existing 2h block that did not prevent the FRIDAY_CLOSE losses.
- No branch/stash/worktree carries Tier-2 work: `git branch -vv`, `git stash list` (empty), `git worktree list`
  (main only), newest non-main ref = 2026-05-06.

## Extra checks (alternative specifications)
- `git diff --stat 205f6fd main -- backtests/` -> empty, exit 0 (no backtest code change at all since #65).
- `git diff --stat 5a02715 main -- src/ backtests/ config.yaml` -> empty, exit 0 (no code/config change since v3.141.0).
- Blob walk over `git rev-list --reverse 205f6fd^..main`: entry_pipeline.py changed only in 53b2baf (#63, ENTER->ENTRY
  decision-log rename), exit_pipeline.py only in 64920a2 (#66, trades-db persist). hybrid_fetcher, ohlcv_cache,
  live_fetcher, unified_scorer, indicator_pipeline, trading_calendar, entry_filters, exit_engine: blob identical
  205f6fd == v3.141.0 == main.
- scanner.py blobs 580bd37 (205f6fd) vs f7dce57 (main) extracted with `git cat-file -p` and `diff`ed: only the
  STALE_GEOM drop (+27 lines) and UNSIZEABLE drop (+17 lines). No forming-bar drop.
- Env caveat: `git blame`, `git show <c>` patches and some old blobs fail with "fatal: mmap failed: Invalid argument"
  in this checkout; worked around with diff-tree, rev-parse blob hashes, cat-file + diff, path-limited diff --stat.

## Sub-claim 4: "engine already negative in May (HYBRID -$2,965 / 29.7% MaxDD over 3 months)"
- Source = 3e88376/205f6fd commit message + CHANGELOG v3.137.4 (l.1239+). These are SELF-REPORTED figures
  (commit-message table), not reproduced here (rerun would need Yahoo data; outside guardrails/timebox).
- The cited HYBRID number is the PRE-fix row, produced by the very engine bug #65 fixed; the repo itself calls the
  29.7% "should never be reachable". POST-fix (= engine in main today): MAX -448 (12.3% DD), HYBRID -945 (12.4%),
  CON -921 (13.4%), SMART -1,528 (19.1%), CARVER -1,647 (21.2%); sum -5,489. PRE-fix MAX was +211 (sum -5,412).
- Direction holds (and is stronger post-fix: all 5 negative), but the quoted figure is the wrong row.

## Verdict: WEAKENED (reran = true)
Reproduced: non-ancestry, empty diffs, identical blobs, #65 content = 3 gaps, Tier-2 items absent at HEAD.
Corrections: (a) cite post-fix engine numbers (HYBRID -$945 / 12.4%; all 5 negative, ~-$5.5K combined, MaxDD
12.3-21.2%), self-reported, not reproduced; (b) branch content reached main via #64 (14a68f5, backtest_production_v2
import fix) AND #65; (c) a 2h Friday-afternoon entry block for equity-like symbols already exists (is_dangerous_hour
l.932-937 -> is_safe_to_trade l.1130 -> entry_pipeline l.511, all 5 can_enter_*), live since >= 2026-02-22; the
Tier-2 "Friday entry gate" would extend it. Also: unified_engine/backtest_production_v2 docstrings advertise EOD_CLOSE
but MarketParams.eod_close and backtest_production_v2._get_market_for_symbol are dead code.

git status --porcelain at end: EMPTY (exit 0) — repo untouched.
