# PyPasyans — Full Typing Epic (every `.py` in scope for ruff + mypy)

**Version:** 0.8.0
**Last updated:** 2026-12-01
**Status:** In progress — Phase 0 complete (green baseline); hardening phases remain
**Scope:** Put *all* Python under both linters, then progressively raise strictness so
we never have to revisit it ("do it properly once").

---

## Legend

| Mark | Meaning |
|------|---------|
| `[x]` | Done |
| `[~]` | In progress / partially done |
| `[ ]` | Not started |

---

## Goal

Every Python file is analysed by **ruff** and **mypy**, with production code held to a
strict bar and legacy/dynamic areas brought in honestly (analysed, narrowly relaxed,
with a documented exit criterion) rather than excluded wholesale.

## Why now

The core engine (`pasyans/compose.py`) had a blanket `ignore_errors = true`, and the GUI
controller + dev tools + tests were outside mypy entirely. Catching type drift early is
cheaper than debugging it later, and a resume-grade project should not ship blind spots.

---

## Phase board

### [x] Phase 0 — Everything in scope, green baseline (2026-12-01)

- **ruff** already covered the whole repo (`pasyans/ utils/ pasyans4.py pasyans-wizard.py`).
- **mypy** now analyses **all 47 source files** (`Success: no issues found in 47 source files`).
- Removed the blanket `ignore_errors` on `pasyans.compose`; fixed its 11 latent issues
  (typed module-level image cache, modern `Image.Resampling`/`Image.Transform` constants,
  `_font()` return union, annotated counters) — behaviour-preserving.
- Fixed genuine annotation bugs surfaced in tooling: `make_set.py` source pools are
  `dict[int, Source]` (were mislabelled `dict[int, Image.Image]`); PIL constants in
  `make_sources.py`/`make_set.py` moved to their real typeshed locations.
- Normalised one outlier qualified import (`test_properties.py`) to the repo's own
  bare-sibling convention, which also resolved a mypy double-name collision.
- Added narrow, **documented** relaxations for the two dynamic areas (see below).
- Gate: `lint.sh` exit 0 · mypy clean across 47 files · pytest 239 passed, 1 skipped.

### [ ] Phase 1 — Raise global strictness incrementally

Add flags one at a time, fixing fallout in **production first**, keeping the gate green:
	- `check_untyped_defs = true`
	- `warn_return_any = true`
	- `no_implicit_optional = true`
	- `strict_equality = true`
Exit: each flag lands in its own green commit.

### [ ] Phase 2 — Strict annotations on production modules

Enable `disallow_untyped_defs` / `disallow_incomplete_defs` for `pasyans.*` and the CLI
entry points; annotate every public function. Exit: production passes with these on.

### [ ] Phase 3 — Harden the test harness typing

Remove the `tests` override by giving the dash-named-module loader proper narrowing
throughout (not just the one `assert` added in Phase 0). Exit: `utils/tests/*` clean with
no override.

### [ ] Phase 4 — Dev-tool polish

Fully annotate `utils/*.py` scripts; drop any residual leniency. Exit: tools clean, strict.

### [ ] Phase 5 — Retire the `pasyans4` relaxation **via the modular refactor**

The 439 `[name-defined]` hits are God-object globals assigned only inside functions. These
are dismantled by `PLAN-modular-event-loop-refactor.md`, not pre-polished here. When that
refactor lands, delete the `disable_error_code` override and type the new structure.
Exit: `pasyans4` (or its successor modules) clean with no disabled codes.

---

## Configuration decisions (the non-obvious parts)

- **No `explicit_package_bases`.** It re-roots module names so every per-module override
  stops matching, regressing previously-clean production files. Avoided.
- **`mypy_path = ["utils"]`** mirrors how pytest's *prepend* import mode puts `utils/` on
  `sys.path` (first dir above the tests lacking `__init__.py`), so bare sibling imports
  (`import compose_set`) resolve canonically.
- **Tool scripts listed individually**, not as the `utils` directory — scanning the dir
  minted duplicate `utils.make_set` names alongside the top-level ones. Listing paths gives
  each script exactly one canonical name.
- **Single import convention:** all siblings imported bare. The lone qualified
  `from utils.make_set import …` was the sole cause of the double-definition abort.

## Intentional relaxations (each has an exit criterion above)

| Module(s) | Relaxation | Rationale | Exit |
|-----------|-----------|-----------|------|
| `pasyans4` | disable `name-defined`,`attr-defined`,`union-attr`; ignore missing imports | Dynamic Tkinter globals; slated for the modular refactor | Phase 5 |
| `tests`, `tests.*` | ignore missing imports | Dash-named modules loaded via `importlib` | Phase 3 |

## Gate definition

`bash lint.sh` (ruff check + format-check + mypy) exits 0 **and** `python -m pytest` is
green. Run this after every phase step.
