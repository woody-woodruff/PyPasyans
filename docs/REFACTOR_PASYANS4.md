# Refactor Plan — `pasyans4.py`

**Status legend:** `[ ]` not started · `[~]` in progress · `[x]` done & verified

**Owner:** WBT research team · **Started:** 2026-02-18 · **Risk:** medium (GUI, no GUI tests)

---

## Why

`pasyans4.py` (2079 lines) is the Tkinter GUI entry point. During the P0–P2
splits the *engine* was extracted into the `pasyans/` package (`model.py`,
`deck.py`, `cli.py`, `webserver.py`), and `pasyans4.py` was rewired to import
them. But the extraction stopped half-way:

1. **Parallel board state.** The GUI keeps board state as module-level globals
   (`spread`, `rots`, `org_rots`, `mat_cnt`, `mat_rots`, `currs`, `nats`,
   `matches`, `card_list`) created inside `main()` via `global` declarations.
   `BoardModel` is constructed in `main()` and merely *shares* those same numpy
   array objects — it is used only for the web bridge's `version` counter.
2. **Parallel rules.** `click_card`, `find_matches`, `match_cards` exist twice:
   once as module functions in `pasyans4.py` (operating on the globals) and once
   as methods on `BoardModel` (`model.py`). The docs claim a "single
   authoritative `BoardModel`"; in the GUI that is only true for the web view.
3. **Dead code.** Orphaned module-level docstrings (leftovers from constants
   that moved into the package) sit at lines ~229–241 doing nothing.
4. **No separation of Tk view from logic.** Card-image rendering, the loading
   overlay, the details window, the settings dialog, and the web-bridge glue all
   live as ~30 module-level functions in one file.

**Goal:** make `pasyans4.py` a thin Tk *view* over `BoardModel`, with the GUI
helpers grouped into cohesive modules, so there is genuinely one source of
truth for board state and rules.

---

## Guiding constraints

- **No GUI tests exist.** The `utils/tests/` suite covers `model`, `deck`,
  `webserver`, `compose_set` — not the Tk layer. So every increment must be
  verified by: `py_compile` + `ruff check` + `ruff format --check` + `pyflakes`
  + the existing `pytest` suite staying green (97 passed / 1 skipped). Manual
  GUI smoke-test is the user's to run.
- **Behaviour-preserving only.** This is a refactor, not a feature change. The
  intentional RNG-reseed-on-click "mystical" behaviour must be preserved
  exactly.
- **Small, independently-committable increments.** Each phase below lands on its
  own with the checks green.

---

## Phases

### Phase 1 — Dead-code removal (low risk) `[x]`
- Remove the orphaned module-level docstrings (lines ~229–241) that are
  leftovers from constants moved into `pasyans/deck.py`.
- Scan for other dead code: unused imports, never-called helpers, stale
  comments referencing retired files (`RGTList.csv`, `RGTCards/`).
- **Verify:** compile + lint + format + pyflakes + pytest green.

### Phase 2 — Extract Tk widget/helper modules (medium risk) `[ ]`
Move cohesive groups of module-level functions into new `pasyans/` modules so
`pasyans4.py` reads as a thin view. Proposed split:
- `pasyans/gui_widgets.py` — `ScrollableFrame`, loading overlay
  (`_show_loading`/`_hide_loading`), status helpers.
- `pasyans/gui_card_images.py` — `card_png`, `load_card_images`,
  `_make_card_image`, `show_card_rot`, `rotate_card`, `flip_card`, `paint_slot`.
- `pasyans/gui_details.py` — `_open_details_window`, `_details_text`,
  `_show_details`, `show_details`.
- `pasyans/gui_settings.py` — `_build_menu`, `_build_settings_dialog`.
- `pasyans/gui_data.py` — `_load_or_generate_card_list`, `_find_defs_csv`,
  `_load_card_defs`, `_diag_self_test`, `_debug_dump`.
- **Verify:** same gate. Import graph must stay acyclic (`pasyans4` → gui_* →
  package engine; gui_* must not import `pasyans4`).

### Phase 3 — Collapse parallel board state onto `BoardModel` (higher risk) `[ ]`
- Make the GUI read/write board state **only** through the `BoardModel`
  instance, deleting the module-level `spread`/`rots`/`matches`/… globals.
- Replace the module-level `click_card`/`find_matches`/`match_cards` with calls
  into `BoardModel`'s methods; add any thin Tk-only callbacks (image generation,
  repaint) as view code that *reacts to* model changes.
- This is the change that makes the "single authoritative model" claim true.
- **Verify:** gate + a new `utils/tests/test_gui_logic.py` for any pure logic
  that becomes testable once decoupled from Tk.

### Phase 4 — Docs reconciliation `[ ]`
- Update `README.md` / `docs/WEB_BRIDGE_PLAN.md` / `CHANGELOG.md` to describe
  the final structure; retire `docs/TODO-view-parity.md` if fully addressed.

---

## Progress log

- **2026-02-18** — Plan drafted. Baseline captured: `py_compile` OK, ruff/format/
  pyflakes clean, 97 passed / 1 skipped.
- **2026-02-18** — **Phase 1 done.** Removed orphaned module-level docstrings
  (constants already live in `pasyans/deck.py`). Verified green.
- **2026-02-18** — **Phase 2 partial.** `ScrollableFrame` was dead code (zero
  instantiations) → deleted it + cleaned 2 dangling refs rather than extracting
  dead code into a new module. Verified green.
- **Phase 2 note:** the live helper functions read module-level board globals,
  so clean extraction is **gated on Phase 3** (collapse state onto `BoardModel`).
  Only state-free helpers can move first.
