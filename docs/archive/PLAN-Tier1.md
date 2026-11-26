# Tier 1 Implementation Plan

**Created:** 2026-11-23  
**Status:** ✅ COMPLETE — all sprints executed 2026-11-23  
**Scope:** High-impact, low-effort items that close the most visible gaps for
enterprise reviewers and Python best-practice checkers.

---

## Sequencing Notes

Items are grouped into **three sprints** ordered by dependency. Within a
sprint, items are independent and can be done in any order or in parallel.
Each sprint is a self-contained unit that can be merged without breaking CI.

> **Rule of thumb:** each item should be a single PR under 150 lines changed.
> If it grows beyond that, split it.

---

## Sprint A — Packaging & Metadata (no code logic changes)

These are pure additions/renames. Zero risk of breaking runtime behaviour.

### A1. Add `py.typed` marker (PEP 561)

**What:** Create an empty `pasyans/py.typed` file. This tells downstream
type-checkers that the package ships inline type information.

**Files touched:**
- `pasyans/py.typed` (new, empty)
- `pyproject.toml` — add `package-data` entry so it's included in builds

**Verify:** `python -c "import pasyans; import importlib.resources; print(importlib.resources.files('pasyans') / 'py.typed')"`

**Why first:** Zero risk, immediately visible on PyPI/package inspection.

---

### A2. Add `__main__.py` for `python -m pasyans`

**What:** Create `pasyans/__main__.py` that imports and calls the main entry
point. This is the standard way to make a package runnable as a module.

**Files touched:**
- `pasyans/__main__.py` (new, ~5 lines)

**Design note:** The current entry point is `pasyans4.py` at the repo root.
`__main__.py` should import from the package, not from `pasyans4.py`. This
means the GUI controller logic needs a callable `main()` that's importable
from within the package. Currently `pasyans4.py` is a script — it will need
a thin `pasyans/app.py` that holds the `main()` function, with `pasyans4.py`
becoming a one-liner that calls it.

**Sequencing:** Do A2 *after* A5 (see below) since both touch the entry point.

**Verify:** `python -m pasyans --dry-run --sources ./test_sources`

---

### A3. Add `--version` flag

**What:** Add `--version` to the CLI parser that prints `pasyans <version>`
and exits.

**Files touched:**
- `pasyans/cli.py` — add `parser.add_argument("--version", action="version", ...)`

**Verify:** `python pasyans4.py --version`

**Why early:** Trivial, one line, immediately expected by any CLI reviewer.

---

### A4. Fix `_build_arg_parser` naming inconsistency

**What:** The function is exported in `__all__` but has a leading underscore.
Rename to `build_parser` (public) or remove from `__all__` (private).

**Decision:** Rename to `build_parser`. It's part of the public interface
(tests import it, docs reference it).

**Files touched:**
- `pasyans/cli.py` — rename function, update `__all__`
- `pasyans4.py` — update import
- `utils/tests/test_cli.py` — update import
- `docs/TechDesign/01-CLI-and-Configuration.md` — update reference

**Verify:** `make check`

---

### A5. Export remaining modules from `__init__.py`

**What:** Add `config`, `gui_dialogs`, `gui_data`, `log`, `webview` to the
package's `__init__.py` exports so they're discoverable via `import pasyans`.

**Files touched:**
- `pasyans/__init__.py` — add imports and `__all__` entries

**Note:** Keep imports lazy (inside `__getattr__`) if any module has heavy
top-level imports. Currently all are lightweight, so direct imports are fine.

**Verify:** `python -c "from pasyans import setup_logging, WebviewProvider"`

---

## Sprint B — Runtime Robustness (small code changes)

These add behaviour but don't change existing logic.

### B1. Graceful shutdown via signal handling

**What:** Register `SIGINT` and `SIGTERM` handlers that trigger a clean
shutdown: stop web server, flush log, destroy Tk window.

**Files touched:**
- `pasyans4.py` — add `signal.signal()` calls before `mainloop()`
- `pasyans/log.py` — add `close_log()` function to flush and close file handle

**Design:**
```python
import signal, atexit

def _graceful_shutdown(signum, frame):
    if web_server:
        web_server.shutdown()
    close_log()
    root.destroy()

signal.signal(signal.SIGINT, _graceful_shutdown)
signal.signal(signal.SIGTERM, _graceful_shutdown)
```

**Edge case:** Tkinter's `mainloop()` catches SIGINT on some platforms.
Test on macOS and Linux. Fallback: use `root.protocol("WM_DELETE_WINDOW", ...)`
(which already exists) plus `atexit.register()` for the log flush.

**Verify:** `kill -TERM <pid>` → clean exit, log flushed, no traceback.

---

### B2. Add `/health` endpoint to web server

**What:** `GET /health` returns `200 {"status": "ok", "uptime_s": N}` with
no authentication. Enables monitoring probes.

**Files touched:**
- `pasyans/webserver.py` — add route in `_handle_request`
- `utils/tests/test_webserver.py` — add test

**Design:** Track `self._start_time = time.monotonic()` in `__init__`.
The health handler is the first check in the routing chain (before auth).

**Verify:** `curl http://127.0.0.1:<port>/health`

---

### B3. Add `--version` to web server info (optional polish)

**What:** Include version string in the `/health` response and in the HTML
join page footer.

**Files touched:**
- `pasyans/webserver.py` — import `__version__`, include in responses

**Verify:** `curl http://127.0.0.1:<port>/health | jq .version`

---

## Sprint C — CI & Governance (config files only)

### C1. Add test coverage reporting

**What:** Add `pytest-cov` to dev dependencies, configure a minimum threshold,
and report coverage in CI.

**Files touched:**
- `pyproject.toml` — add `pytest-cov` to `[project.optional-dependencies].dev`
- `pyproject.toml` — add `[tool.pytest.ini_options]` with `addopts = "--cov=pasyans --cov-fail-under=85"`
- `.github/workflows/ci.yml` — update test step to include `--cov-report=xml`
- `.github/workflows/ci.yml` — optionally upload to Codecov or just fail on threshold

**Note:** Start threshold at 85% (current coverage is likely ~80% given the
GUI module is untested). Raise to 90% once integration tests are added.

**Verify:** `make test` shows coverage table; `make test` fails if below threshold.

---

### C2. Add Dependabot config

**What:** Weekly PR from Dependabot for pip dependency updates.

**Files touched:**
- `.github/dependabot.yml` (new)

**Content:**
```yaml
version: 2
updates:
  - package-ecosystem: "pip"
    directory: "/"
    schedule:
      interval: "weekly"
    open-pull-requests-limit: 5
```

**Verify:** After push to GitHub, check Settings → Security → Dependabot is active.

---

### C3. Add PR and Issue templates

**What:** Standard templates that guide contributors and show process maturity.

**Files touched:**
- `.github/PULL_REQUEST_TEMPLATE.md` (new)
- `.github/ISSUE_TEMPLATE/bug_report.md` (new)
- `.github/ISSUE_TEMPLATE/feature_request.md` (new)

**PR template should include:** description, linked issue, test plan,
checklist (lint passes, tests pass, docs updated).

---

### C4. Add CODEOWNERS

**What:** Define who reviews what. For a solo/small team project, this
signals governance awareness.

**Files touched:**
- `.github/CODEOWNERS` (new)

**Content:** Map `*` to the primary maintainer, optionally split `docs/`
and `pasyans/` ownership.

---

## Sprint D — Resolve the `sys.path` Hack (item 19)

This is the largest item and touches the most files. It's isolated into its
own sprint because it requires coordinated changes across the package, utils,
tests, and docs.

### D1. Make `utils/` a proper package

**What:** Convert `utils/` into a proper Python package so `compose_set` and
`make_set` can be imported via normal relative/absolute imports.

**Option A (recommended):** Move `compose_set.py` into `pasyans/` as
`pasyans/compose.py`. It's a library module used by both the runtime
(`deck.py`) and the authoring tools. The authoring CLI (`make_set.py`) stays
in `utils/` and imports from `pasyans.compose`.

**Option B:** Keep `utils/` as a top-level package with `__init__.py` and
add it to `pyproject.toml` packages list.

**Decision needed:** Option A is cleaner (one package, clear ownership).
Option B preserves the existing directory layout.

**Files touched (Option A):**
- `pasyans/compose.py` (new — moved from `utils/compose_set.py`)
- `pasyans/deck.py` — replace `sys.path` hack with `from .compose import ...`
- `utils/make_set.py` — replace `sys.path` hack with `from pasyans.compose import ...`
- `pasyans-wizard.py` — same
- `utils/tests/test_compose_set.py` — update imports
- `pyproject.toml` — remove any `sys.path` related config
- `docs/TechDesign/02-Deck-Engine.md` — update dependency section
- `docs/TechDesign/10-Card-Set-Authoring.md` — update dependency section
- `mypy` config — remove `ignore_missing_imports` for `compose_set`

**Verify:** `make check` passes; `grep -r "sys.path" pasyans/ utils/` returns nothing.

**Risk:** Medium. Touches many files but each change is mechanical (import
path swap). The test suite catches any missed references.

---

## Execution Order

```
Sprint A (parallel)     Sprint B (parallel)     Sprint C (parallel)     Sprint D
─────────────────       ─────────────────       ─────────────────       ─────────
A1 py.typed             B1 signals              C1 coverage             D1 sys.path
A2 __main__.py ←── after A5                     C2 dependabot
A3 --version                                    C3 templates
A4 rename parser                                C4 CODEOWNERS
A5 __init__ exports
```

**Recommended PR sequence:**
1. A1 + A3 + A4 + A5 (one PR: "packaging metadata cleanup")
2. A2 (separate PR: "add __main__.py entry point")
3. B1 (separate PR: "graceful shutdown")
4. B2 + B3 (one PR: "health endpoint")
5. C1 (separate PR: "test coverage")
6. C2 + C3 + C4 (one PR: "CI governance files")
7. D1 (separate PR: "resolve sys.path hack — move compose_set into package")

Total: ~7 PRs, each independently mergeable.
