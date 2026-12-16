# Contributing to PyPasyans

Thanks for your interest in improving PyPasyans. This document covers setting up
a development environment and the checks every change is expected to pass.

## Development setup

Python **3.12+** is required (the engine uses `X | None` typing and other
3.10+ syntax throughout).

```bash
# Clone and install in editable mode with dev tools (pytest, hypothesis, ruff, mypy, pyflakes)
git clone git@github.com:woody-woodruff/PyPasyans.git
cd PyPasyans
python -m pip install -e ".[dev]"
```

Tkinter is used by the desktop GUI and ships with CPython on most systems; on
Debian/Ubuntu it is a separate package (`sudo apt-get install python3-tk`). The
automated test suite does **not** require a display — it exercises the model,
compositor, toolchain, and web bridge headlessly.

## Quality gates

All changes must pass these checks before they are merged:

```bash
# Lint (pyflakes + ruff check + ruff format --check + mypy + inline-JS syntax check)
make lint        # or: bash lint.sh

# Tests with coverage gate (package ≥84 %, entry-point scripts ≥20 % each)
python -m pytest -q

# Or both
make check       # = make lint && make test
```

The CI workflow runs the same checks on every push and pull request.

- **Lint & types:** formatting is owned by **ruff format** (tabs, 176‑column budget — see
  `[tool.ruff]` in `pyproject.toml`); run `make format` and commit the result rather than
  hand-formatting. `pyflakes` and `ruff check` guard against unused imports and other findings.
  `mypy` type-checks every shipped, tested and tooling file — the package and `utils/` enforce
  strict signatures, so annotate new code accordingly.
- A `pre-commit` config is provided (`.pre-commit-config.yaml`); enable it with
  `pre-commit install` to run these gates automatically on commit.

## Commit & pull-request etiquette

- Keep commits focused; one logical change per commit.
- Reference the relevant doc when a change alters behaviour documented in
  `docs/` (notably `docs/archive/WEB_BRIDGE_PLAN.md` for the web bridge).
- Add or update tests alongside behaviour changes — the suite is the contract
  for the model, compositor, and web bridge.

## Security issues

Please do **not** open a public issue for a security vulnerability. See
[SECURITY.md](SECURITY.md) for how to report one.
