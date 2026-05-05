# Contributing

## Local development setup

```bash
# Clone and install in editable mode with dev dependencies
pip install -e ".[dev,backtesting]"

# Install pre-commit hooks
pre-commit install
```

## Code quality standards

The repository enforces a strict tooling stack. Every commit runs the hooks
below through `.pre-commit-config.yaml`; the same checks gate every PR in
CI (`.github/workflows/ci.yml`).

### Linting — ruff

```bash
ruff check src/ cli/ scripts/ tests/ backtests/
ruff format src/ cli/ scripts/ tests/ backtests/
```

The config in `pyproject.toml` enables 40+ rule groups (E, W, F, I, UP, B,
SIM, RUF, C4, PTH, RET, TC, PIE, T20, PLC, PLE, PLW, PLR, PERF, FBT, A, COM,
DTZ, ISC, ICN, LOG, G, INP, PT, RSE, S, TID, ARG, ERA, FLY, N, YTT, FURB,
TRY) with an explicit `ignore` list. Each ignore entry has a one-line
justification — when adding to the list, include the reason.

Do NOT migrate to `select = ["ALL"]` without a written decision: several
ignored rules (G004, PLC0415, TRY300 etc.) reflect documented team choices
that `--unsafe-fixes` would silently undo.

### Type checking — mypy + pyright

Both run in strict mode against `src/`:

```bash
mypy src/ --strict
pyright src/
```

`pyproject.toml` enables `strict = true` plus `warn_return_any`,
`disallow_any_generics`, `disallow_untyped_defs`, `disallow_untyped_calls`,
`disallow_incomplete_defs`, `check_untyped_defs`, `no_implicit_optional`,
`warn_redundant_casts`, `warn_unused_ignores`, `warn_no_return`.

Prefer `Protocol` over `Any` for duck-typed arguments (see
`CircuitBreakerConfigLike` in `src/risk/circuit_breaker.py` and `SignalLike`
in `src/persistence/signal_store.py` for examples).

### Zero-`type:ignore` policy in `src/core/` and `src/signals/`

v3.132.6: these two packages must have **zero `type: ignore[arg-type]`**
on `float(x)` / numeric-coercion sites. The pattern is:

```python
# Wrong (requires per-site suppression):
value = signal.get("score")  # Any
if _is_nan_or_none(value):
    return False
if not (MIN <= float(value) <= MAX):  # type: ignore[arg-type]
    ...

# Right (TypeGuard narrows; mypy happy):
value = signal.get("score")  # Any
if not _is_valid_number(value):  # TypeGuard[float]
    return False
if not (MIN <= value <= MAX):  # mypy knows value: float
    ...
```

The `_is_valid_number` helper in `src/signals/validation.py` is the
canonical TypeGuard for signal numeric fields. The `_as_float` helper
in `src/signals/unified_scorer.py` is the canonical coercion helper
for hot-path score composition.

Remaining 3 legitimate `type: ignore` in `src/core/types.py` are
dataclass-via-dict construction (JSON deserialization contracts) and
one monkey-patch (`Position.__init__` augmented for initial_shares
tracking). Those are documented; new suppressions in these two
packages should be rejected in review.

### Tests — pytest

```bash
pytest                          # dev loop (~98s, skips slow)
pytest -m ""                    # full suite (~60s)
pytest -m "" -n auto            # parallel via xdist
pytest -m slow                  # only NSGA-II / parquet benchmarks
python -m pytest tests/test_foo.py -x -q   # single file
```

The default `addopts` in `pyproject.toml` runs `-m 'not slow' -n auto`. CI
enforces a coverage floor of 75% via `pyproject.toml [tool.coverage.report]
fail_under = 75` (single source — recalibrated from 80% in v3.133.2; CLI
flag `--cov-fail-under=80` removed from `.github/workflows/ci.yml`). When
adding new code that is not covered, either add tests or raise the floor
deliberately in `pyproject.toml`.

## Commit hygiene

- **One fix = one commit**. Atomic, reviewable diffs.
- Reference the finding ID (`Finding: F001`) when fixing a backlog item.
- Commit messages should explain the *why* in their body, not just the
  *what*. See `git log` for style references (Phase 2 and Phase 3
  commits are a good template).
- Run `pre-commit run --all-files` before opening a PR to catch anything
  the staged-file hooks missed.
- Never bypass hooks with `--no-verify`.

## Before opening a PR

1. `ruff check src/ cli/ scripts/ tests/` — must be clean.
2. `mypy src/ --strict` — must report 0 errors.
3. `pytest -q` — must pass.
4. For PRs that touch risk/execution code: update the relevant docs
   (`docs/CHANGELOG.md`, `docs/BUG_PREVENTION.md` if a bug pattern was
   fixed, `CLAUDE.md` if a golden rule was affected).
5. If the change modifies `config.yaml`, update the 4-file sync per
   `CLAUDE.md` Golden Rule #3.

## Audit moratorium (2026-04-19)

`findings/` is closed to new entries. The 37 audit artifacts accumulated
over ~3 months were moved to `archive/findings/` and are reference-only.
See `findings/README.md` for rationale and lift conditions.

**Policy**:
1. No new `AGENT_0X.md`, `AUDIT_YYYY-MM-DD.md`, `PHASE_X_REPORT.md`, or
   similar sweep outputs. If you run a review, the output must be a PR
   that deletes LOC, not a markdown.
2. **PR net-negative until convergence**: until `src_LOC : test_LOC`
   drops from the current 1.7:1 (70,635 src / 42,281 tests) to 1:1 by
   elimination, every maintenance PR must delete more LOC than it adds.
   New-feature PRs are exempt but still subject to delete-first for the
   code they touch.

## Recurring-bug post-mortem rule

When a pattern in `docs/BUG_PREVENTION.md` reaches **2 or more
occurrences** (same symptom patched in 2+ versions), the next PR that
patches it is **blocked** until a post-mortem (`docs/templates/post_mortem.md`)
identifying the architectural root cause is committed alongside the fix.
The post-mortem must propose a canonical fix that reduces the number of
sites where the bug could recur from N to 1.

Example canonical case: USD-vs-local-currency appeared in v3.45.3,
v3.46.0, v3.47.1 as three distinct bugs (BUG_PREVENTION items #28, #35,
#37). The correct response is one `to_usd(price, symbol)` helper at the
scanner boundary plus a test that fails if any downstream path receives
local-currency prices — not three local patches and three catalogue
entries.
