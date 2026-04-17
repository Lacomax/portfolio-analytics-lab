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

### Tests — pytest

```bash
pytest                          # dev loop (~98s, skips slow)
pytest -m ""                    # full suite (~60s)
pytest -m "" -n auto            # parallel via xdist
pytest -m slow                  # only NSGA-II / parquet benchmarks
python -m pytest tests/test_foo.py -x -q   # single file
```

The default `addopts` in `pyproject.toml` runs `-m 'not slow' -n auto`. CI
enforces a coverage floor of 65% via `--cov-fail-under=65`. When adding
new code that is not covered, either add tests or raise the floor
deliberately in `.github/workflows/ci.yml`.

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

## Audit backlog

`findings/backlog_*.json` holds the running audit backlog with per-finding
status (`FIXED` / `SKIPPED` / `PENDING`). When fixing a backlog item, flip
its entry to `FIXED` with the commit SHA and a one-line `fix_notes`.
