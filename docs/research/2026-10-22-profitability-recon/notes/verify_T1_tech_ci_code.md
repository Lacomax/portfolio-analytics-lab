# verify T1_tech — CI red since 2026-07-03 (lens: code-reading + re-execution)

Work dir: C:/Users/user/AppData/Local/Temp/claude/C--Users-user-OneDrive-Dokumente-13-Claude-ai-Personal-Tradebot/20ca5cfc-99be-4486-b6ab-7a3076fe9f95/scratchpad/recon/work/verify/T1_tech/

## Re-executed (read-only gh/git)
- `gh run list --limit 40 --json ...` -> only 2 runs after last green: 28661736099 (2026-07-03, 6ea66d1, failure),
  39830968121 (2026-10-22, 39e8faf, failure). Last green 26116672415 (2026-05-19, 73cb216). Only workflow: CI (ci.yml).
- `gh run view <id> --json jobs`:
  - Oct 22: Tests FAIL, pyright FAIL, ruff FAIL (step `check` failed, `format --check` SKIPPED -> never ran), mypy OK.
  - Jul 3: Tests FAIL; pyright, ruff (both steps), mypy OK.
  - pytest step durations: May 19 3m32s, Jul 3 3m31s, Oct 22 3m29s. CONFIRMED.
- `gh run view 39830968121 --log-failed` -> run_39830968121_logfailed.txt; `--log` -> run_39830968121_full.txt
  - pytest: exactly 1 failure tests/test_carry_scorer.py::TestCentralBankRates::test_rates_not_stale "Rates are 235 days old (max 120)"; coverage 76.76% (gate 75 passes). CONFIRMED.
  - pyright: "19 errors, 1792 warnings"; all 19 are pandas-typing (8 files: validation.py x6, indicator_pipeline.py x3,
    hybrid_fetcher x2, scanner x2, market_regime x2, cfd_scorer x2, carry_scorer x1, macro_scorer x1). CONFIRMED.
  - ruff 0.17.1 (`ruff check`): 17 errors = ISC004 x12 (scripts/generate_workflow_pptx.py) + **PLR0917 x4**
    (paper_trader_v4.py:482, src/paper_trading/entry_pipeline.py:142, src/signals/unified_scorer.py:323,
    src/utils/notification_queue.py:195) + **LOG004 x1** (telegram_daemon.py:1075). Claim's "PLR0917 x2" UNDERCOUNTS.
- `gh run view 28661736099 --log[-failed]` -> HTTP 410 (logs gone). May runs also 410. CONFIRMED expired.
- Check-run annotations survive log expiry (`gh api repos/Lacomax/tradebot/check-runs/<job>/annotations`):
  Jul 3 Tests job: "Process completed with exit code 1." at log line **90**; Oct 22 Tests job: same message at line **90**
  (Oct 22 failed-step log has exactly 90 lines with 1 failure). Same code (see below) + same log length => strong
  circumstantial support that Jul 3 had the same single failure. (New evidence, not in the claim.)
- CI installed versions on Oct 22 (pip log, pyright job): pandas 3.1.0, numpy 2.5.4, pyright 1.1.414, ruff 0.17.1,
  mypy 2.4.0, yfinance 1.7.0, scipy 1.18.1. Runner ubuntu-24.04 (20261012/20261021), Python 3.12.15.
  NOTE: `pip install pyright` step is a no-op ("Requirement already satisfied ... 1.1.414"): pyright comes from
  `.[dev]` extra `pyright>=1.1.400`. ruff-action@v3 logs "Found ruff version in requirements file: >=0.8.0" -> resolves to
  latest. Mechanism = floors in pyproject [dev], effect = unpinned (claim directionally right, mechanism slightly off).

## Code diff (git diff-tree -r --name-status; git diff/archive hit "mmap failed" = OneDrive-dehydrated objects)
- 6ea66d1 (Jul 3: ruff+pyright GREEN) -> 39e8faf (Oct 22: RED): only .gitignore (3 added ignore entries), CLAUDE.md,
  docs/plans/tradebot_audit.txt, docs/tradebot_commands.txt. **Zero .py/.toml/.json changes**; pyproject identical
  (cat-file diff rc=0). => pyright/ruff flips are environment drift, stronger than the claim's May-19 comparison.
- 73cb216 -> 6ea66d1 .py changes: src/config/{dataclasses,loader}.py, src/core/trading_config.py,
  src/persistence/trading_db/repositories/decisions.py + 3 tests; none of the 8 pyright / 6 ruff flagged files.
- LAST_RATES_UPDATE = "2026-03-01", STALE_RATES_DAYS = 120 identical at 73cb216, 6ea66d1, 39e8faf
  (src/signals/carry_scorer.py:52,78). Test uses datetime.now(UTC) (tests/test_carry_scorer.py:91-95).
  Ages: May 19 = 79 (pass), Jul 3 = 124 (fail), Oct 22 = 235 (fail). Bomb armed from 2026-06-30 (age 121).

## Local reproduction on an exact copy of 39e8faf (scratch tree recon/vt)
- `git archive` fails (mmap = dehydrated pack objects), so tracked files were tar-copied from the clean working tree
  (`git ls-files -z | tar --force-local --null -T - -cf ...`), CRLF->LF normalized, and every one of the 478 files
  verified byte-identical to its index blob (work/verify/T1_tech/normalize_and_verify_tree.py: match_asis=190,
  match_after_crlf_to_lf=288, mismatch=0). Tree at recon/vt (short path: Python MAX_PATH issue at the long path).
- ruff (cd recon/vt; `ruff check --no-cache .` / `ruff format --no-cache --check .`):
  - tradebot env ruff 0.15.7: check "All checks passed!" rc=0; format "312 files already formatted" rc=0.
  - base anaconda ruff 0.14.11: 3x RUF100 (unused noqa) -> code is tuned to ~0.15.
  - `ruff rule ISC004|LOG004|PLR0917` on 0.15.7: all three "in preview and not stable".
  - 0.15.7 `--preview --select ISC004,LOG004,PLR0917`: exactly 17 hits, location+rule set IDENTICAL to CI's 17
    (ci_ruff_sorted.txt vs ruff0157_preview_3rules.txt). => mechanism: ruff 0.16/0.17 stabilized these preview
    rules, auto-enabled by the "ISC"/"LOG"/"PLR" selectors in pyproject. Pure tool drift. CONFIRMED.
  - PyPI timeline (work/verify/T1_tech/pypi_timeline.py -> pypi_timeline.out.txt): latest ruff at Jul 3 run =
    0.15.20; 0.16.0 (2026-07-23) ... 0.17.1 (2026-10-15) in between. Consistent with Jul 3 green.
- pyright (cd recon/vt; tradebot env pyright 1.1.408, `--pythonpath <tradebot python> src/`):
  - pandas 3.0.2 (installed): 0 errors, 1805 warnings (rc=0).
  - pandas 3.0.6 via extraPaths (wheel sha256-verified, .py/.pyi extracted to recon/p306; config vt/pyright_p306.json): 0 errors.
  - pandas 3.1.0 via extraPaths (recon/p310; vt/pyright_p310.json): 21 errors, **1792 warnings** (CI: 19 errors,
    1792 warnings). All 18 CI error locations reproduced (compare_pyright.py -> compare_pyright.out.txt) + 2 extra
    (hybrid_fetcher.py:1013/1023, same message type).
  - PyPI: pandas 3.1.0 uploaded 2026-10-22 11:54 UTC, ~6.5 h before the CI run (18:23 UTC). Latest at Jul 3 = 3.0.3.
  => pyright red is DEPENDENCY drift (pandas>=2.2.0 floor -> 3.1.0), reproducible with an OLD pyright; pyright version
     drift (1.1.411 -> 1.1.414) is not needed. "pin pyright" alone would NOT have fixed it; pin/cap pandas (lock) would.
- `pip install pyright` CI step is a no-op (pyright comes from [dev] `pyright>=1.1.400`); ruff-action reads `ruff>=0.8.0`
  from pyproject. Effect = unpinned, as claimed.

## Verdict draft
Core claim confirmed by re-execution. Corrections: (1) ruff = 17 errors: ISC004 x12 + PLR0917 x4 + LOG004 x1 (not
PLR0917 x2); `ruff format --check` was skipped (unknown under 0.17.1). (2) pyright drift is caused by pandas 3.1.0
(released the same morning), not by the unpinned pyright. (3) Jul 3 inference strengthened by check-run annotations
(failure at log line 90 in both runs; identical code => same single failure, near-certain).

## Final checks
- ruff changelog (curl raw.githubusercontent.com/astral-sh/ruff/main/changelogs/0.16.x.md -> work/verify/T1_tech/ruff_CHANGELOG_0.16.x.md):
  "## 0.16.0 ... ### Stabilization" lists ISC004, LOG004, PLR0917 => mechanism VERIFIED (0.16.0 on PyPI 2026-07-23, after Jul 3).
  0.17.0 also stabilized a formatter behavior ("may cause existing imports to be reformatted", breaking) -> the skipped
  `ruff format --check` step may fail too once `check` is fixed (unverified).
- pandas 3.1.0 and 3.0.6 wheels ship NO py.typed -> trigger is changed inline annotations in pandas 3.1.0 source.
- Caveats: local pyright 1.1.408 + pandas 3.1.0 gave 21 errors (2 extra at hybrid_fetcher.py:1013/1023 vs CI 1.1.414);
  local numpy 2.4.4 vs CI 2.5.4; May 8 3m21s duration not re-measured (May 19/Jul 3/Oct 22 = 3m32s/3m31s/3m29s re-measured).
- Fix-plan note: src/signals/carry_scorer.py:379-391 `_check_rates_staleness` ALREADY logs a runtime WARNING when rates > 120 d;
  the unit test only duplicates it with wall-clock time.
- Repo: `git status --porcelain` empty at end. All artifacts in scratch (recon/vt, recon/p306, recon/p310, recon/dlw, work/verify/T1_tech).
VERDICT: confirmed (with corrections above).
