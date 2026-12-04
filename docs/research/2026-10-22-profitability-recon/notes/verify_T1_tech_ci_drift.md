# verify_T1_tech_ci_drift — adversarial verification of the T1_tech CI claim

Agent: verifier (T1_tech CI lens: empirical) · Date: 2026-10-22 · READ-ONLY
Work dir: C:/Users/user/AppData/Local/Temp/claude/C--Users-user-OneDrive-Dokumente-13-Claude-ai-Personal-Tradebot/20ca5cfc-99be-4486-b6ab-7a3076fe9f95/scratchpad/recon/work/verify/T1_tech/

Claim under test: CI on main red since 2026-07-03; Oct-22 run failed pytest (only test_rates_not_stale, 235 d,
rates ~2026-03-01), pyright (19 pandas-typing errors), ruff (ISC004 x12, PLR0917 x2); only mypy passed; flagged
files unchanged since last green (2026-05-19) => tool drift (unpinned ruff-action@v3 / pip install pyright, floors
only, no lock); July failure inferred (logs expired); CI pytest step ~3.5 min.

## Step 1 — re-ran the cited gh commands (saved logs in work dir)
- `gh run list --limit 40 --json ...` : main runs: 39830968121 (2026-10-22, failure, 39e8faf), 28661736099
  (2026-07-03, failure, 6ea66d1), 26116672415 (2026-05-19, success, 73cb216). No main runs in between.
  Only one workflow exists (`gh workflow list --all` -> CI). 6790a72 (committed 05-21) and 5a02715 (07-03) have no
  own run => pushed together with 6ea66d1 on 07-03.
- `gh run view <id> --json jobs` (step timestamps):
  * 2026-10-22: Tests FAIL, pyright FAIL, ruff FAIL (check step; format step skipped), mypy OK.
  * 2026-07-03: Tests FAIL, pyright OK, ruff OK (both steps), mypy OK.   <-- pyright/ruff were GREEN on 07-03
  * 2026-05-19: all 4 OK.
  * pytest step: 05-19 18:21:47->18:25:19 = 3m32s; 07-03 12:52:08->12:55:39 = 3m31s; 10-22 18:24:41->18:28:10 = 3m29s.
- `gh run view 28661736099 --log-failed` and `--log` -> `HTTP 410` (gone); same for 26116672415. Logs expired.
- `gh run view 39830968121 --log` (full, 5,102 lines, saved run_39830968121_full.log):
  * pytest short summary: exactly 1 FAILED, 0 ERROR: tests/test_carry_scorer.py::TestCentralBankRates::
    test_rates_not_stale "Rates are 235 days old (max 120)"; coverage 76.76% >= 75 gate.
  * pyright: "19 errors, 1792 warnings"; all 19 are pandas-typed expressions (Series/DataFrame truthiness,
    concat overloads, Series arithmetic, Series->float) in 8 files: validation.py (6), indicator_pipeline.py (3),
    hybrid_fetcher.py (2), scanner.py (2), market_regime.py (2), cfd_scorer.py (2), carry_scorer.py (1), macro_scorer.py (1).
  * ruff: ISC004 x12 (scripts/generate_workflow_pptx.py), PLR0917 x2 (paper_trader_v4.py:482, entry_pipeline.py:142).
  * Versions CI resolved on 10-22: ruff 0.17.1 (ruff-action: "Found ruff version in requirements file: >=0.8.0"),
    pyright 1.1.414 (installed by `pip install -e .[dev,backtesting]` via `pyright>=1.1.400`; the extra
    `pip install pyright` step is a no-op), pandas 3.1.0, numpy 2.5.4, mypy 2.4.0, pytest 9.1.1, Python 3.12.15.
- Code: `LAST_RATES_UPDATE = "2026-03-01"` (src/signals/carry_scorer.py:78), `STALE_RATES_DAYS = 120`;
  test uses un-frozen `datetime.now(tz=UTC)` (tests/test_carry_scorer.py:91-95).
- Pins: pyproject deps + dev extras are `>=` floors (ruff>=0.8.0, pyright>=1.1.400, pandas>=2.2.0 ...);
  requirements.txt / requirements-dev.txt are also floors only; no *.lock/uv.lock/poetry.lock/constraints file.
- `git diff --stat 6ea66d1 39e8faf` -> only .gitignore (+8), CLAUDE.md (+3), docs/plans/tradebot_audit.txt,
  docs/tradebot_commands.txt. Zero changes in src/, scripts/, tests/, paper_trader_v4.py, pyproject, ci.yml, pyrightconfig.
- `git diff --stat 73cb216 39e8faf` -> local git fails "fatal: mmap failed: Invalid argument" (OneDrive dehydration);
  to be checked via GitHub compare API.
- Local env (tradebot): ruff 0.15.7, pandas 3.0.2, numpy 2.4.4, freezegun 1.5.5.

## Step 2 — May-19 baseline check via GitHub API (local git diff hits OneDrive mmap error)
- `gh api repos/Lacomax/tradebot/compare/73cb216...39e8faf` -> 5 commits, 20 files (saved compare_73cb216_39e8faf.txt).
  NONE of the 11 flagged files (8 pyright, 3 ruff) changed; ci.yml and pyrightconfig.json unchanged; pyproject.toml
  diff = version string only (3.140.9 -> 3.141.0); .gitignore only adds _Legacy/, claude-web/, docs/commands.txt.
  Code changes in range: config.yaml, src/config/{dataclasses,loader}.py, src/core/trading_config.py, decisions repo
  + migration, 3 test files. => the claim's literal "flagged files unchanged since 2026-05-19" is TRUE.
- Stronger baseline: on 2026-07-03 (6ea66d1) pyright and ruff were GREEN; 6ea66d1..39e8faf changes no code/config at all.
- carry_scorer constants identical at 73cb216, 6ea66d1, 39e8faf (LAST_RATES_UPDATE "2026-03-01", STALE 120); test
  lines 91-95 identical (md5 966692c5...).
- Oct-22 log: `pip install pyright` -> "Requirement already satisfied: pyright ... (1.1.414)" (no-op step; version
  came from `pyright>=1.1.400` in [dev]). ruff-action: "Found ruff version in requirements file: >=0.8.0" -> 0.17.1.

## Step 3 — empirical: ruff (local 0.15.7, --no-fix --no-cache, read-only)
- `ruff rule ISC004` / `ruff rule PLR0917` (0.15.7): both "This rule is in preview and is not stable".
  pyproject selects "ISC" and "PLR" groups, no `preview = true`.
- `ruff check --no-fix --no-cache .` (whole repo, project config) -> "All checks passed!" (exit 0).
- `ruff check --no-fix --no-cache --preview --select ISC004,PLR0917 .` -> 16 findings: ISC004 x12 at EXACTLY the 12
  CI lines; PLR0917 at the 2 CI sites (paper_trader_v4.py:482, entry_pipeline.py:142) + 2 extra sites CI 0.17.1 did
  NOT flag (unified_scorer.py:323, notification_queue.py:195) => stable-in-0.17.1 semantics differ slightly from
  0.15.7-preview; mechanism = preview rules promoted to stable and picked up by the "ISC"/"PLR" group selectors.
  (Outputs: ruff_0157_repo_nopreview.txt, ruff_0157_repo_preview_isc004_plr0917.txt.)

## Step 4 — empirical: time bomb (timebomb_check.py, runs the REAL test method under freezegun, no pytest)
- Command: `PYTHONDONTWRITEBYTECODE=1 C:/Users/user/anaconda3/envs/tradebot/python.exe timebomb_check.py`
- 2026-05-19T18:21:47Z PASS; 2026-06-29T23:59:59Z PASS; 2026-06-30T00:00Z FAIL 121 d; 2026-07-03T12:52:08Z FAIL 124 d;
  2026-10-22T18:24:41Z FAIL 235 d (identical message to CI). First run without registering the module in sys.modules
  showed 235 d for all (= unfrozen real clock) - fixed, documented in script.

## Step 5 — empirical: pyright (cached npx pyright 1.1.409, node index.js, no download)
- `node <npm-cache>/_npx/110e52990071af13/node_modules/pyright/index.js --outputjson --pythonpath <tradebot python> src/`
  run from repo root (repo pyrightconfig.json): 133 files, errorCount 0, warningCount 1805 (CI: 19 errors, 1792 warnings).
  At the CI error lines, 1.1.409 + pandas 3.0.2 emits only reportUnknown* WARNINGS. => same code, older resolved
  toolchain = green. Drift reproduced; pyright-vs-pandas attribution pending.
- Attribution pyright 1.1.414 vs pandas 3.1.0 NOT separated: would require downloading pyright 1.1.414 or the
  pandas 3.1.0 wheel (skipped: no-install guardrail, verdict-neutral). All 19 errors are on pandas-typed expressions,
  so pandas annotation drift is at least as plausible as pyright drift => "resolved toolchain + dependency drift".

## Step 6 — remaining checks
- pytest step durations: 05-08 3m21s & 3m23s (runs 25552052744, 25578732466), 05-19 3m32s, 07-03 3m31s, 10-22 3m29s.
- 2026-07-03 = Friday = NYSE Independence Day (observed) per src/calendar/trading_calendar.py:81; v3.141.0 (5a02715)
  also changed tests/test_core_entry_filters.py and tests/test_config_loader.py (in the 07-03 run). The same test code
  passes on 10-22 except the rates test, so the time bomb (deterministic FAIL from 2026-06-30) SUFFICES to explain the
  07-03 red but is not PROVEN unique (logs 410). Claim already says "inferred" -> correct epistemic status.
- Oct-22 ruff `format --check` step was SKIPPED (check step failed first) => ruff-0.17.1 drift may be undercounted.
- `git -C <repo> status --porcelain` -> empty (verified after all runs).

## Verdict: CONFIRMED (re-ran), with precision corrections
1. Every number reproduced from the live Actions API/log: red runs 07-03 & 10-22, no runs in between; 10-22: 1 FAILED
   test (rates 235 d, LAST_RATES_UPDATE = 2026-03-01 exactly), pyright 19 errors / 1792 warnings, ruff ISC004 x12 +
   PLR0917 x2, mypy OK; pytest step 3m21s-3m32s; 07-03/05-19 logs HTTP 410.
2. Drift demonstrated empirically, not just inferred: same code is green under the older local toolchain
   (ruff 0.15.7: "All checks passed"; pyright 1.1.409 + pandas 3.0.2: 0 errors) and the exact ruff findings appear when
   the two preview rules are switched on. Time bomb reproduced with the real test under freezegun.
3. Corrections: (a) baseline: pyright/ruff were still GREEN on 2026-07-03 and 6ea66d1..39e8faf has zero code/config
   change -> the drift window is 07-03..10-22 (stronger than the May-19 framing, which is also true per API compare).
   (b) The moving parts are the pyproject FLOORS: ruff-action@v3 resolved `ruff>=0.8.0` from pyproject -> 0.17.1;
   pyright 1.1.414 came from `pyright>=1.1.400` in [dev]; the `pip install pyright` CI line, AS WRITTEN, is a no-op.
   Fix points (corrected after review): changing that line to `pip install pyright==<ver>` WOULD pin pyright (pip
   downgrades to satisfy an explicit pin); changing the action tag (@v3 -> @v3.x.y) would NOT pin ruff (the action reads
   the spec from pyproject) -> use `with: version:` on ruff-action or `ruff==` in pyproject. Neither pins pandas (floated
   to 3.1.0, at least as plausible a cause of the 19 pyright errors) -> a constraints/lock file is still required
   (+ the unpinned `npx pyright` pre-commit hook).
   (c) Ruff mechanism: ISC004 & PLR0917 are preview-only in 0.15.7 and became active via the "ISC"/"PLR" selectors in
   0.17.1. (d) Pyright cause = pyright 1.1.414 and/or pandas 3.1.0 (not separated), i.e. toolchain+dependency drift.
   (e) Ruff count may be incomplete (format step skipped).
