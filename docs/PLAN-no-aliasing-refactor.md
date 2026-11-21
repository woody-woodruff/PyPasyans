# Plan — No-Aliasing Refactor & Remaining Work

Status: **proposed**. Supersedes the forward-looking parts of
`docs/REFACTOR_PASYANS4.md` (which stays as the dead-code / history record).

Goal: make `BoardModel` the single, authoritative owner of board state with
**no aliasing and no name-translation layer**, then carry the remaining
cleanup (wizard parity, module extraction, doc reconciliation).

---

## Verified starting facts (read from the code, not assumed)

- `main()` builds its own numpy buffers as locals: `deck` (~1790), `spread`
  (1793), `rots` (1810), `org_rots` (1813), `match_rotations` (1816),
  `natural_matches` (1819), plus `current_values` / `match_count` / `matches`.
- `main()` then constructs `model = BoardModel(...)` (~1836) and **aliases the
  same array objects onto it**: `model.spread = spread`, `model.rots = rots`,
  … through `model.matches = matches` / `model.deck = deck` (the alias block,
  ~1836–1846). So there is exactly **one** set of buffers; the model and the
  module globals are the *same objects*, not parallel copies.
- ~30 module-level GUI functions read/write the **module globals** directly
  (via `global` declarations), not `model.*`.
- `find_matches()` already delegates to `model.find_matches()`.
- `match_cards()` is a legitimate Tk callback wrapper: re-seed RNG →
  `model.match_cards()` → repaint + version bookkeeping.
- `click_card()` is the **one genuine duplication** of `model.click()`'s state
  machine, but it is **Tk-interleaved** (loading overlay, lazy
  `compositor.generate_face`, status text). `model.click()` is well-tested
  (reveal / advance / draw / deck-empty / void-noop).
- Wizard staleness: `pasyans-wizard.py` emits every `cli.py` flag **except**
  `--void-file` and `--slot-img-file`.
- Names already naturalized this session: `nats→natural_matches`,
  `currs→current_values`, `mat_cnt→match_count`, `mat_rots→match_rotations`.

## Hard constraint on verification (read first)

There are **no GUI tests** and Tkinter **cannot run headless** here. The
97-test suite covers `model` / `deck` / `webserver` / `compose_set` only. So:

- Anything touching `BoardModel` rule methods is verifiable by tests.
- Anything touching the Tkinter view (state ownership in the GUI functions,
  the wizard UI, module extraction of view code) is verifiable only by
  `py_compile` + ruff + pyflakes + the existing suite, **plus a manual GUI
  smoke-test the author runs after each phase.**

Each phase below is scoped so it can be committed green, and flags which parts
need the manual smoke-test.

---

## Phase 0 — Safety net (precondition, low risk, fully testable)

- Add headless tests that drive `BoardModel` rule methods directly through a
  full scripted game (click → reveal → match → `match_cards`), asserting the
  `natural_matches` / `current_values` / `match_count` transitions and the
  `version` bump contract. These lock current behaviour so the ownership
  change can't silently alter the rules.
- Add a one-page manual GUI smoke-test checklist (in this doc) the author runs
  after each later phase: launch, click a card (reveal + rotate), draw from
  deck, hit a match (highlight + match position), save/load session, open web
  view.

## Phase 1 — Single owner of buffers (remove the alias block)

- Make `BoardModel.__init__` build (or accept) the buffers so there is exactly
  one set created in one place; delete the duplicate `np.zeros/np.full`
  allocations in `main()`.
- Delete the alias block (`model.spread = spread`, …).
- Rewrite the ~30 GUI functions to read/write `model.spread` / `model.rots` /
  … instead of the module globals, and delete the module-level globals and
  their `global` declarations.
- Keep a single module-level `model` reference (already exists) as the handle
  the view functions use.
- **Verify:** compile + ruff + pyflakes + suite green, then **manual GUI
  smoke-test**. Do this in sub-slices (one function group at a time) so a
  regression is easy to bisect; commit each green slice.

## Phase 2 — Delegate `click_card` to the model (finish single-source rules)

- Naive delegation is **not** behaviour-preserving. `model.click()` bumps
  `version` on the deck-empty path (the GUI does not), returns `None` for both
  "deck empty" and "just rotated" (the GUI's distinct deck-empty status text
  would be lost), and changes overlay ordering.
- Add a richer `model.click()` result: `(drawn_card_id | None, deck_empty:
  bool)` and **stop** bumping `version` on the deck-empty path. Update the
  model tests to the new contract.
- Rewrite `click_card()` to call `model.click()` for the mutation and keep
  only the Tk side-effects (loading overlay, lazy image-gen, status text,
  repaint) around it.
- **Verify:** new/updated model tests (headless) + **manual GUI smoke-test**.

## Phase 3 — Wizard parity (bounded, mostly testable)

- `build_argv` already emits `--void-file` / `--slot-img-file` when the cfg
  keys are present; what's missing is the UI. Add two file-picker rows
  (mirroring the existing `_dir_choice` factory with `askopenfilename`) and
  populate `void_file` / `slot_img_file` in `_collect()`.
- Add a **headless unit test for `build_argv`** (it is a pure function)
  asserting the two flags appear when the cfg keys are set and are absent
  otherwise. This is the part that can be CI-verified.
- **Verify:** `build_argv` unit test + **manual wizard smoke-test** (launch,
  pick a void file, confirm the preview command line shows `--void-file`).

## Phase 4 — Module extraction (the original "split")

- Now that state lives on `model`, extract cohesive helper groups from
  `pasyans4.py` into `pasyans/gui_*.py` modules (e.g. `gui_data` for the
  CSV/compositor helpers, `gui_dialogs` for the settings/details windows),
  passing `model` (or the specific arrays) as parameters instead of reading
  globals.
- Keep the import graph acyclic: `pasyans4` → `gui_*` → package engine
  (`model`/`deck`/`cli`). `pasyans4` stays the entry point.
- **Verify:** compile + ruff + pyflakes + suite green, then **manual GUI
  smoke-test**. One module per commit.

## Phase 5 — Doc reconciliation

- Update `README.md` / `docs/*` to describe the single-owner `BoardModel`
  design once Phases 1–2 land; retire `docs/REFACTOR_PASYANS4.md` forward
  items into this doc's progress log.
- Roll `CHANGELOG.md` under `[Unreleased]` as each phase lands.

## Phase 6 — Product backlog (beyond the refactor)

The refactor above is *structural*. The product backlog below is the remaining
*feature/verification* work, tracked authoritatively in `docs/TODO-view-parity.md`
and summarized here so this plan covers everything outstanding. Verify each
item against that doc before starting (it is the source of truth; this is a
pointer, not a duplicate).

- **Friend-view manual launch checks** (view-parity §3.2, "Never launched"):
  run the Tk app and confirm the *Recent clicks* pane and reply button render;
  re-pair in a browser after a server restart and confirm pairing survives.
  These have never been exercised by hand — they are the highest-value
  unverified surface.
- **Untested web-bridge paths** (view-parity §3.3):
  - the `blocked` rejection reason has **no test** — add one;
  - the reply path is only tested single-client — add a multi-client test.
- **JS syntax gate** (view-parity §8): wire the documented
  `node --check` step on the extracted `<script>` from
  `pasyans/web/board.html` into CI so web-view edits can't ship broken JS.
- **Doc landscape cleanup**: `docs/WEB_BRIDGE_PLAN.md` and
  `docs/ENTERPRISE_PROJECT.md` are largely historical/architectural; fold any
  still-open lines into `TODO-view-parity.md` so there is exactly one live
  backlog, then mark the others historical.

---

## Progress log

_(append a dated line per committed slice: what changed, gate result, whether a
manual smoke-test is owed.)_

- (plan authored; no code changed yet)
