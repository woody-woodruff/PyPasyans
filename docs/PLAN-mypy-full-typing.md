# PyPasyans — Full Typing Epic (every `.py` in scope for ruff + mypy)

**Version:** 0.9.0
**Last updated:** 2026-12-03
**Status:** In progress — Phases 0–4 complete (global strictness + library signatures + test hardening + dev-tool polish); only Phase 5 remains, which is blocked on the modular event-loop refactor (`pasyans4`/`wizard`/`webserver` relaxations retire as that work lands)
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
- **Test files are TOP-LEVEL modules.** mypy sets `base_dir = utils/tests`, so each is named
  `test_deck`, `test_events`, … — *not* `tests.*` or `utils.tests.*`. Per-module overrides
  must enumerate those bare names (the override generator reads them from disk). New test
  files must be added there until Phase 3 removes the relaxation.
- Added narrow, **documented** relaxations for the two dynamic areas (see below).
- Gate: `lint.sh` exit 0 · mypy clean across 47 files · pytest 239 passed, 1 skipped.

### [x] Phase 1 — Raise global strictness incrementally (done 2026-12-01)

Add flags one at a time, fixing fallout in **production first**, keeping the gate green:
	- `check_untyped_defs = true`
	- `warn_return_any = true`
	- `no_implicit_optional = true`
	- `strict_equality = true`
Exit: each flag lands in its own green commit.

**Landed (each a green commit):**
	- `no_implicit_optional` + `strict_equality` — zero fallout.
	- `warn_return_any` — fixed production: typed `BackAssigner.__init__` assets as
	  `Sequence[BackAsset]`; cast `ImageFont.truetype()` (returns `Any` in this PIL stub).
	- `check_untyped_defs` — fixed production `webserver.do_POST`: gave each approve/deny/
	  block branch its own local instead of rebinding one narrowed `client`. Required narrow
	  documented relaxations for the dynamic GUI entry point (`pasyans-wizard`) and the test
	  suite (see below).

### [x] Phase 2 — Strict annotations on the `pasyans.*` library (done 2026-12-01)

Enabled `disallow_untyped_defs` / `disallow_incomplete_defs` for the package via an override.
Annotated `__init__`, `deck`, `model`, `compose` (batch A), then `backs` and `gui_dialogs`.
Injected GUI collaborators typed honestly (`store: PairingStore`, `events: Sequence[ClickEvent]`,
duck-typed `web_server: Any`) under `TYPE_CHECKING` guards; `pasyans4`'s Friends button now narrows
its optional store before calling `open_pairing_dialog`.

**Deferred:** `pasyans.webserver` is exempt from these two flags. Its real shapes differ from naive
signatures (`card_png` is a *callable* factory, not `bytes`; `card_defs` isn't `list[dict[str,str]]`),
so hand-typing current glue is churn that `PLAN-modular-event-loop-refactor.md` rewrites anyway.
Exit: the modular refactor types its successor.

Exit: library passes with both flags on (webserver excepted). ✅

### [x] Phase 3 — Harden the test harness typing (done 2026-12-01)

Removed `disable_error_code` from the `utils.tests` override and fixed all ~22 underlying issues
properly instead of suppressing them: command lists typed `list[Command]`; drained clicks narrowed via
`isinstance(LocalClick)`; `_make_handler` given a real `PairingStore()`; `status`/`headers` dicts annotated;
`TestWedgeCompositor.comp` declared and its optional `plan` validated once in `setUpClass` into a
non-optional attribute; AST targets narrowed to `ast.Name`; the loose `*args/**kwargs` splat replaced
with an explicit typed `build_payload` call. The tests override now retains only `ignore_missing_imports`
(numpy has no stubs) — no behavioural error codes are suppressed. Exit met: `utils/tests/*` clean. ✅

### [x] Phase 4 — Dev-tool polish (done 2026-12-01)

Held the real `utils/*.py` tools to strict signatures via a new override (`check_js`, `compose_set`,
`export_set`, `make_cards`, `make_lorem_defs`, `make_set`, `make_sources`). Most were already annotated;
only five defs needed types: `export_set.adjacencies/build_edges/verify` got `deck/rows/cols -> int`
(their existing `rng/edge_range/n_pairs/wdir` annotations left intact), and `make_sources.forward_coeffs`
/`invert_coeffs` typed as `tuple[float, ...]`. Exit met: tools clean under strict flags. ✅

**Caution logged:** an automated header rewriter briefly clobbered `build_edges`'s correct signature by
misreading it; runtime tests caught it. Lesson for future passes: verify each rewrite against the real
signature and run the behavioural suite before trusting a bulk edit.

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
| `pasyans-wizard` | disable `arg-type`,`misc`; ignore missing imports | Dynamic Tkinter `**kwargs` widget construction whose stub types are unhelpful | Modular refactor |
| test modules (`test_deck`, …) | ignore missing imports; disable `arg-type`,`union-attr`,`var-annotated`,`attr-defined` | Dynamic test helpers + `importlib` harness loading dash-named modules | Phase 3 |

## Gate definition

`bash lint.sh` (ruff check + format-check + mypy) exits 0 **and** `python -m pytest` is
green. Run this after every phase step.
