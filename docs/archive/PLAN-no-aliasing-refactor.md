# Plan — No-Aliasing Refactor & Remaining Work

Status: **Phases 0–5 + loose ends complete; Phase 6 automated backlog complete**
(see Progress log). The operator friend-view panel (recent-clicks pane + reply button)
**does exist** — `open_pairing_dialog` in `pasyans/gui_dialogs.py`. Its pure logic is now
extracted and tested headlessly (`format_time`/`format_click_line`/`next_reply_target` +
the `clicks_since`/`queue_reply` store contract); only the thin Tk glue (widget build,
`_send_reply` button wiring) remains a manual check (a `Toplevel` needs a display).
Supersedes the forward-looking parts of `docs/REFACTOR_PASYANS4.md` (dead-code/history).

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

- **Friend-view manual launch checks** (view-parity §3.2, "Never launched") —
  **automated where it can be; the rest is a genuine manual-only check (Tk), not a gap:**
  - *"re-pair after a server restart, confirm pairing survives"* — ✅ **automated** by
    `test_approved_client_survives_server_restart`. The store is in-memory and is
    *reused* across a server restart (the `PairingStore` outlives the HTTP server), so an
    approved token stays valid on a fresh server bound to a new port — no re-pairing.
    (There is no disk persistence; "survives" = the store instance persists.)
  - *"Recent clicks pane and reply button render"* — the panel **exists**: it is
    `open_pairing_dialog` in `pasyans/gui_dialogs.py` (extracted from `pasyans4.py` in
    Phase 4) — a "Recent clicks" feed (`clicks_box`) plus a reply entry + **Reply** button.
    *(An earlier revision of this plan wrongly called this a "feature gap" — it was an
    incomplete search that missed `gui_dialogs.py`; corrected here.)* Its **store contract**
    is tested (`clicks_since` cursor via `test_click_is_logged_for_operator`; per-token
    `queue_reply` via the reply-isolation tests), and the friend-side receiving pane
    (`#opmsg`) is structure-tested. The dialog's **pure logic is now extracted** into
    module-level functions — `format_time`, `format_click_line` (the feed line, using the
    event's wall-clock `ts`) and `next_reply_target` (retarget the reply to the newest
    clicker) — and covered headlessly by `utils/tests/test_gui_dialogs.py`. What remains a
    **manual launch check** is only the thin Tk glue (building the `Toplevel`, the
    `_send_reply` button wiring) — it needs a display and can't run in the headless suite.
- **Untested web-bridge paths** (view-parity §3.3):
  - the `blocked` rejection reason has **no test** — ✅ **DONE (with a correction)** —
    added `test_blocked_ip_connection_is_dropped`. Finding: the plan's premise was
    slightly off. A *blocked* IP is **not** answered with a `reason` body — `do_GET`/
    `do_POST` close the connection with no HTTP response (D14), so the request fails at
    the transport layer. The test asserts that drop. Side note: this makes the `"blocked"`
    branch of `_auth_reason` unreachable over HTTP (the drop precedes routing) — harmless
    defensive code, left in place.
  - the reply path is only tested single-client — ✅ **DONE** — added
    `test_replies_are_isolated_per_client` (store-level: per-token queues never
    cross) and `test_operator_reply_is_per_client_over_sse` (two live SSE streams
    each drain only their own token's reply).
- **JS syntax gate** (view-parity §8): ✅ **DONE** — `utils/check_js.py` runs
  `node --check` on the inline `<script>` of `pasyans/web/*.html`, wired into
  `lint.sh` (CI-enforced; self-skips without node).
- **Doc landscape cleanup**: ✅ **DONE** — `WEB_BRIDGE_PLAN.md` and
  `ENTERPRISE_PROJECT.md` marked historical/architectural (banners pointing here);
  their still-open product items folded into this Phase 6 list below.
- **Type-checking gate** (folded from `ENTERPRISE_PROJECT.md` Future phases): ✅
  **DONE (scoped)** — `mypy` added to dev extras + `[tool.mypy]` config, wired into
  `lint.sh`/CI, scoped to `pasyans/` + `pasyans-wizard.py` (both clean; 10 latent
  typing bugs fixed in the process). Future tightening: enable `check_untyped_defs`
  (surfaces 3 real `Client | None` assignments in `webserver` + Tkinter-stub noise in
  the wizard), extend to `utils/` (~22 PIL-stub/annotation errors in the dev tools),
  and `pasyans4.py` (434 errors — the dynamic view controller, likely never gated).
- **Structured logging / observability** (folded from `ENTERPRISE_PROJECT.md`): ✅
  **DONE (scoped)** — `pasyans/log.py` provides `get_logger` + `configure_logging`;
  the package (`deck.py`, `gui_data.py`) logs through it instead of `print`; the app
  configures handlers at startup. Library convention (no handlers in the library,
  NullHandler default). Future: convert `pasyans4.py`'s own CLI prints; the wizard
  stays a standalone launcher (intentionally not coupled to the package logger).
- **Config-file layer** (folded from `ENTERPRISE_PROJECT.md`): ✅ **DONE (scoped)** —
  `pasyans/config.py` reads an optional TOML file (flat or `[pasyans]` table) whose keys
  are parser dests; precedence **defaults < config < explicit flags** via a two-pass
  `parse_args`; `--config PATH` on the shared parser (wizard included); a dedicated
  `grid = [rows, cols]` key expands to the `rows`/`cols` dests (plain `rows`/`cols` ints
  also work); when no `--config` is given, `find_config()` auto-discovers `./pasyans.toml`
  (CWD only); bad files degrade to CLI-only. Also closed the Phase 6.2 loose end where
  `args.log` was parsed but never applied — added `level_from_name()` + a `--log` flag and
  wired `configure_logging(level_from_name(args.log))`.
  - ✅ **`rows`/`cols` defect (fixed).** The old code routed any `rows`/`cols` key through
    `_convert_grid`, which required a `[r, c]` pair and assigned the whole tuple to one
    dest — so plain `rows = 4`/`cols = 6` were rejected and `rows = [4, 6]` set `args.rows`
    to a tuple. Replaced with a dedicated `grid = [r, c]` key that expands to both dests as
    ints; `rows`/`cols` now flow through the generic path as ordinary int dests. Verified:
    `grid=[4,6]`→4×6, `rows=4/cols=6`→4×6, `--rows 9` overrides a config grid, bad
    `grid="10x6"` degrades to built-ins.
---

## Progress log

_(append a dated line per committed slice: what changed, gate result, whether a
manual smoke-test is owed.)_

- (plan authored; no code changed yet)

- **Phase 0 — done (headless-verified).** Added
  `utils/tests/test_model_scripted.py` (5 tests): a deterministic 2×2 board with
  a *natural* horizontal match walked through the full lifecycle
  (`find_matches → match_cards → reset → zero`), plus a click version-bump test.
  Pins the **actual** version-bump contract. Gate: `py_compile` OK, `pyflakes`
  clean, `ruff check` clean, `ruff format --check` clean, suite **102 passed /
  1 skipped** (was 97+1). **Manual GUI smoke-test owed** (see checklist below) —
  no view code changed in Phase 0, so it is a baseline sanity check only.

  **Discrepancy found vs. plan prose:** the plan says `find_matches` bumps
  `version` "only if `any_match`". The actual code does **not** bump `version`
  in `find_matches` at all — bumps live only in `click` / `reset` / `zero` /
  `match_cards` (each +1). The new test pins the real behaviour; the prose above
  should be corrected when convenient.

### Manual GUI smoke-test checklist (repeatable; run after each view-touching slice)

Run `python3 pasyans4.py` and confirm, in order:
1. Window opens; empty grid draws with the deal in progress (cards land).
2. Click an empty cell → a card is drawn and placed (rotation = deal rotation).
3. Click a placed card → it advances one rotation step; match highlights update.
4. `Match` → matching neighbours lock (rotations go negative / stay locked).
5. `Reset` → all placed cards return to their deal-time rotation.
6. `Zero` → all revealed cards snap to rotation 0.
7. Save a session, restart, load it → board reproduces exactly.
8. No traceback in the terminal during any of the above.

- **Phase 1 — done (headless-verified).** `BoardModel` is now the single owner of
  all board buffers. Converted every view function to read/write `model.X`
  (`_update_status`, `_debug_dump`, `show_card_rot`, `show_match_details`,
  `reset_cards`, `zero_cards`, `set_bttn_clrs`, `match_cards`, `save_session`,
  `load_session`, `click_card`, `_poll_remote_changes`), then deleted the alias
  block, the 9 duplicate `np.zeros/np.full` allocations in `main()`, and the 9
  buffer names from the `global` block. Verified with a `tokenize`-based audit:
  **0** real code references to the bare buffer globals remain. Gate each slice:
  `py_compile` OK, `pyflakes` clean, `ruff check` clean, suite **102 passed /
  1 skipped** throughout. **Manual GUI smoke-test owed** (checklist above) —
  presumed passing per operator instruction.

  **Equivalence note (flagged, not silently ignored):** `main()` had filled
  `natural_matches` with `UNSET_ROT` (-63) while `BoardModel.__init__` uses `0`.
  This is provably unobservable — `find_matches()` does `fill(0)` before any
  reader runs, and every reader gates on `match_count > 0` (only `find_matches`
  sets that). The lone surviving fill is now `model`'s `0`.

- **Phase 2 — analysis done; design fork surfaced before editing.** Read
  `model.click()` (returns the drawn card id on a draw, `None` on
  reveal/advance/deck-empty) and the GUI `click_card` (does the rotation/draw
  rules **inline**, not via `model.click()`). Two facts that change the plan:
  1. `model.click()` has a **second production consumer the plan didn't list**:
     `pasyans/webserver.py:578` does `drawn = model.click(x, y)` and serialises
     it straight into the remote JSON field `"drawn"`. Changing the return type
     is a breaking change to that remote contract and must be done in lockstep
     with the webserver (covered by `test_webserver.py`).
  2. The GUI `click_card` does **not** call `model.click()` today, so the
     model+webserver+tests contract change is fully CI-verifiable and can land
     as its own sub-slice, leaving the GUI `click_card` delegation as a separate
     smoke-test-only sub-slice.

  **Decision needed before the contract change:** shape of the richer result —
  `(drawn_card_id, kind)` tuple vs a small `dataclass`/namedtuple, and the
  `kind` vocabulary (e.g. `drawn` / `deck_empty` / `rotated` / `occupied`) the
  GUI uses to pick the status-bar message. Awaiting operator's pick.

- **Phase 2a — done (CI-verified, committed).** Picked the richer-result shape
  the plan left open: a `NamedTuple` `ClickResult(drawn, kind)` (satisfies both
  "tuple" and "small result object"). `model.click()` now returns it with
  `kind` ∈ {`drawn`, `deck_empty`, `rotated`, `void`}. Updated the **webserver**
  consumer to read `.drawn` so the remote JSON `"drawn"` field stays
  byte-identical, and updated the model click tests to `.drawn`. A guarded
  dry-run caught two things before writing: a `return None` *inside the
  docstring* (not a code path) and a **fourth** real return — the
  `void_cells` guard — which became `ClickResult(None, "void")`. Gate:
  `py_compile` OK, `pyflakes` clean, `ruff` "All checks passed!", suite
  **102 passed / 1 skipped**.

  **Phase 2b — remaining, behavior-sensitive (smoke-test-only).** Rewriting the
  GUI `click_card` to delegate to `model.click()` is NOT behavior-preserving as
  the plan warns: `model.click()` bumps `version` on the deck-empty path but the
  GUI does not, and `version` is the remote-sync token. Delegating as-is would
  make deck-empty clicks bump version (spurious remote repaints). Needs an
  explicit call: adopt model's version semantics, or have the GUI suppress the
  bump on `kind == "deck_empty"`. Flagging rather than silently changing remote
  behaviour.

- **Phase 2b — decisive finding; still needs an explicit call (NOT started).**
  Confirmed the plan author's warning is load-bearing, not theoretical: the GUI
  *does* read `model.version` — `_last_version` (lines 515–520) and the SSE-poll
  repaint trigger `model.version += 1` / `_last_version["v"] = model.version`
  (lines 856–857). So delegating `click_card` to `model.click()` as-is would make
  a deck-empty click bump `version`, which drives the SSE poll and forces remote
  repaints — a remote-protocol behavior change, not a cosmetic view change.
  **Decision needed before 2b:** should a deck-empty click bump `version`?
  (a) yes — adopt model semantics everywhere (simplest, single source, but new
  remote repaint on empty-deck clicks); or (b) no — GUI must suppress the bump,
  which means `click_card` cannot be a thin delegate and the deck-empty branch
  stays GUI-side. This is a product/protocol choice; flagging rather than
  silently changing remote behaviour. Everything CI-verifiable in Phase 2 (2a) is
  done and committed.

- **Phase 2b — done (option (a) adopted; awaiting GUI smoke test).** Operator
  picked (a): model version semantics everywhere. Rewrote the GUI `click_card`
  as a thin delegate: one `model.click(x, y)` call, then `ClickResult.kind`
  branches for view work only — `void` returns silently; `deck_empty` sets the
  status message and stamps `_last_version` (the model has already bumped
  `version`; Tk has nothing to paint, and the SSE poll keeps its own cursor so
  browsers still get the state-neutral repaint); `drawn` shows the loading
  overlay and lazily generates the face; every non-void path ends with
  `_update_status` / `show_card_rot` / `_debug_dump` and stamps
  `_last_version` instead of bumping. The "mystical" reseed now happens only
  inside the model; the GUI just refreshes `_seed_var` from
  `random.getstate()`. The remote-behaviour worry from the finding above
  turned out moot: the web path already ran through `model.click()`, so
  browser-originated deck-empty clicks bumped `version` and pushed all along —
  option (a) makes Tk match it rather than changing the protocol.
  Gate: `py_compile` OK, `pyflakes` clean, `ruff` "All checks passed!", suite
  **102 passed / 1 skipped**. The `ruff format` gate is red on
  `pasyans/model.py` (Phase 2a leftover) and `pasyans4.py` (older) — verified
  red at HEAD too, so it is pre-existing and left for a separate touch-up.

- **Phase 3 — done (headless-gated; awaiting manual wizard smoke test).**
  Gave the wizard file-pickers for `--void-file` / `--slot-img-file`. Plan
  correction: the claim "build_argv already emits the flags when the cfg keys
  are present" was optimistic — it did not; the emission blocks were added
  too (pass-through, mirroring the `--void` idiom, with a guard so the
  `Other…` sentinel can never reach the engine command line). UI mirrors the
  `_dir_choice` factory with `askopenfilename` (JSON filetypes), two vars in
  `WizardApp.__init__`, two rows in the Directories frame, and
  `void_file` / `slot_img_file` keys in `_collect()`. New headless test
  `utils/tests/test_wizard.py` (importlib-loads the dash-named script;
  `build_argv` is pure so no Tk is created) pins: flags absent when unset,
  present when set, sentinel never emitted. Gate: suite **105 passed /
  1 skipped**, pyflakes + ruff clean on the new code (the pre-existing
  `ruff format` debt on model.py / pasyans4.py stays deferred by request).
  Pre-existing quirk left untouched: `_dir_row` builds its combobox without a
  `values=` argument, so the directory dropdowns may be inert — flagged for a
  later phase, not widened here.


- **Phase 4 — in progress (first slice: web-view helper).** Started the module
  extraction. First cohesive helper group pulled out of `pasyans4.py` is the web
  bridge's native-resolution PNG face provider: `card_png` + its per-(card, rot)
  cache moved into a new `pasyans/webview.py` as `make_card_png_provider(images,
  images_lock)`. The app injects the lazily-built `images` list and the
  `_images_lock` that guards it (the lock stays in `pasyans4.py` because it also
  guards the Tk writer in `show_card_rot`); the module owns the cache and imports
  only stdlib — never `pasyans4` — so the dependency direction stays one-way.
  This is a helper-group extraction in the spirit of Phase 4 (pass state as
  parameters, no new coupling), though the plan's named examples were `gui_*`;
  the PNG provider is web-view code, so `webview.py` is the honest name.
  Verification: `make check` green (lint.sh exit 0; 113 passed, +8 new
  `test_webview.py` headless tests, 1 skipped); plus an end-to-end HTTP smoke
  check (provider → real `start_server` → `GET /card/0.png?rot=1` returns a valid
  PNG, unrevealed card 404s). Manual `--web` GUI smoke still owed by the operator.
  Housekeeping: a pre-existing `ruff 0.17` blank-line drift on `model.py` /
  `pasyans4.py` had `lint.sh` exiting 1 (CI red); reformatted (tabs preserved via
  `indent-style = "tab"`) to restore the green gate. Next slice: `gui_data`
  (the CSV / card-list loaders `_load_or_generate_card_list`, `_find_defs_csv`,
  `_load_card_defs`), passing the `args`-derived values as parameters.

- **Phase 4 — slice 2: `gui_data`.** Extracted the CSV / card-list loaders from
  `pasyans4.py` into `pasyans/gui_data.py`: `load_or_generate_card_list(
  edge_range, allow_duplicates, match_once)`, `find_defs_csv(src_dir)`,
  `load_card_defs(card_defs_csv)`. They take runtime config as parameters instead
  of reading the `args` / `card_defs_csv` globals; `card_defs_csv` therefore
  dropped from `main()`'s `global` block (now a plain local — nothing else read
  it). `DECK_SIZE` / `CardDataGenerator` imported directly from `pasyans.deck`;
  the module imports only the package, never `pasyans4`. Dropped the now-unused
  `CardDataGenerator` import from `pasyans4.py`.
  Process note: my first transcription of `_load_card_defs` was reconstructed from
  a *truncated* read and was wrong (it does art-sheet remap + `np.loadtxt`, not the
  edge-matrix parse I'd guessed). Caught it by re-reading the real bodies before
  deleting, then rewrote faithfully. Verification: a throwaway **differential test**
  ran the new functions against the originals from `git HEAD` on engine / art-sheet
  / multi-variant / empty / missing fixtures and a seeded generation — all matched;
  then locked in with `utils/tests/test_gui_data.py` (9 tests). `make check` green
  (lint.sh exit 0; 122 passed, 1 skipped). Next slice: `gui_dialogs`
  (`open_pairing_dialog`, `show_match_details`) — higher-risk Tk, needs care.

- **Phase 4 — slice 3: `gui_dialogs` (partial — the real dialog).** Extracted the
  operator web-friends approval window from `pasyans4.py` into `pasyans/gui_dialogs.py`:
  `open_pairing_dialog(root, store, web_server)` and its `copy_share_link(win,
  web_server)` helper (was `_copy_share_link`). They take root / pairing store / live
  web server as parameters instead of reading the `root` / `_pairing_store` /
  `_web_server` globals; the "Friends" button now calls via a lambda. Built by
  extracting the function bodies verbatim (sed) + minimal parameterization edits, to
  avoid the slice-2 transcription mistake. Dropped the now-unused `socket` import from
  `pasyans4.py`.
  Scope decision: `show_match_details` was NOT extracted. Despite the plan grouping it
  under "dialogs", it is a view-controller — it mutates the board display and reads
  ~10 globals/helpers (`frm`, `model`, `card_defs`, `_status_msg`, `_seed_var`,
  `_pairing_store`, plus calls `find_matches` / `show_card_rot` / `_update_status` /
  `zap_labels`). Extracting it would be a large dependency-injection rewrite with zero
  suite coverage — out of proportion to a "dialog move". Recommend it stay in
  `pasyans4.py` (or become its own future "view controller" task).
  Verification: real-Tk smoke test (dialog builds a `Toplevel`, `copy_share_link`
  resolves `http://<host>.local:<port>`, `store=None` returns cleanly); `make check`
  green (lint.sh exit 0; 122 passed, 1 skipped). Manual GUI smoke owed by operator.
  Pre-existing bug noticed (NOT fixed, out of scope): the Save/Open session buttons are
  created twice in `main()` (duplicate `ttk.Button(...).grid(...)` lines) — harmless
  (second pair overwrites the same grid cells) but wasteful; flagged for a later pass.

## Progress log — Phase 5 (doc reconciliation)

- **Phase 5 — in progress.** Reconciled the live docs with the current
  architecture. README: architecture tree now lists the three extracted modules
  (`webview.py`, `gui_data.py`, `gui_dialogs.py`); test-count badge + Features line
  refreshed 97 → 122 passing; "Project layout" line notes the view helpers. Added a
  supersession banner to `docs/REFACTOR_PASYANS4.md` pointing forward work at this
  plan (it stays as the dead-code / history record). Historical test counts in
  `REFACTOR_PASYANS4.md` and `ENTERPRISE_PROJECT.md` (pinned to v0.5.0) left as-is —
  they are versioned history, not live claims. CHANGELOG `[Unreleased]` rolled with
  the three extraction slices + this doc pass.
  Still open in Phase 5 / loose ends: (a) JS syntax gate — wire `node --check` on the
  `<script>` extracted from `pasyans/web/board.html` into CI (needs node in CI; not
  done); (b) doc-landscape cleanup — fold any still-open lines from
  `WEB_BRIDGE_PLAN.md` / `ENTERPRISE_PROJECT.md` into `TODO-view-parity.md` so there
  is exactly one forward-looking list (not done); (c) CONTRIBUTING refresh if the
  module split changed the dev workflow (reviewed — unchanged, no edit needed).

- **Loose end (a) — JS syntax gate: DONE.** Added `utils/check_js.py` (executable,
  matching the `utils/*.py` shebang+exec convention): extracts each inline
  `<script>` (no `src=`) from `pasyans/web/*.html` and runs `node --check`; wired
  into `lint.sh` so CI (which ships node) enforces it, and it self-skips with a
  warning when node is absent so local runs aren't blocked. Verified: passes the real
  `board.html`, fails a deliberately-broken script with a clear SyntaxError.
  Remaining loose ends: (b) doc-landscape cleanup (fold `WEB_BRIDGE_PLAN.md` /
  `ENTERPRISE_PROJECT.md` open lines into `TODO-view-parity.md`); (c) none —
  CONTRIBUTING reviewed, no change needed.

## Progress log — Phase 6 (product backlog)

- **Phase 6.1 — type-check gate: DONE (scoped).** Added `mypy` (dev extra +
  `[tool.mypy]`, `python_version=3.12`, `ignore_missing_imports`) wired into
  `lint.sh`/CI. Scoped to `pasyans/` + `pasyans-wizard.py` (the shipped, clean
  boundary) — `pasyans4.py` (434 errors, dynamic Tk) and `utils/` (~22, dev tools)
  excluded, mirroring the Phase 4 "gate the clean boundary, not the view controller"
  decision. Fixed 10 latent typing bugs to reach green: `webserver._details` was
  mis-annotated `str` but holds a record list; `deck` used deprecated
  `Image.LANCZOS` (→ `Image.Resampling.LANCZOS`); `deck` `best`/`_back` needed an
  assert/annotation; `webview` over-narrowed `images`; `gui_dialogs` could concat a
  `None` name; `webserver` `tok` var reused across `str`/`str|None` + a monkeypatch
  attr needed a targeted ignore. All behaviour-preserving (122 tests pass).
  `check_untyped_defs` left off (Tkinter-stub noise in the wizard); enabling it + the
  3 `Client | None` issues it reveals, `utils/`, and `pasyans4.py` are future work.
  Remaining Phase 6: structured logging, config-file layer.

- **Phase 6.2 — structured logging: DONE (scoped).** Added `pasyans/log.py`
  (`get_logger` + idempotent `configure_logging`; NullHandler on the package root so
  importing without configuring stays quiet). Library convention honoured: modules
  emit, the app configures. Converted the package diagnostics — `deck.py` (6 prints:
  WARN/ERROR→stderr, deck-built→INFO) and `gui_data.py` (3 `[INFO] card definitions`
  prints) — to logger calls. `pasyans4.py` calls `configure_logging()` right after
  arg parsing (before deck build). Format `[LEVEL] message` preserves the historical
  output; INFO→stdout, WARNING+→stderr (verified via subprocess). The standalone
  wizard launcher keeps its own `print` (not coupled to the package); `pasyans4.py`'s
  own CLI prints left as-is (app output, not library diagnostics).
  Caught the slice-2 trap again: my earlier truncated `sed` reads showed wrong print
  text, so the first regex pass matched nothing — re-read the actual file before
  converting. `make check` green (lint.sh exit 0 incl. mypy over 10 files; 122 passed).
  Remaining Phase 6: config-file layer.

## Progress log — Phase 6.3 (config-file layer)

> Correction note: an earlier version of this entry was written from a truncated
> read of `config.py` and overstated what existed (it claimed `find_config` was
> already present, described a `grid`/`pairs` expansion that does not exist, and
> cited a non-existent `if dest in argv` skip). Rewritten below against the real
> code; the `rows`/`cols` defect it surfaced is now flagged.

- **Phase 6.3 — config-file layer: DONE (scoped).** New
  `pasyans/config.py` (stdlib `tomllib`, no new dep):
  - `load_config(path)` reads a flat TOML table, or a `[pasyans]` sub-table when
    present (`table = data.get("pasyans"); if not isinstance(table, dict):
    table = data`), normalises dashes→underscores to match parser dests, and
    returns `{}` on any read/parse error (logged, never raises).
  - `apply_config_defaults(parser, cfg)` matches keys to parser dests, warns and
    skips unknown keys, never overwrites the `config` dest, and applies the rest
    via `parser.set_defaults`.
  - Precedence **built-in defaults < config < explicit CLI flags** via a two-pass
    `cli.parse_args`: pass 1 `parse_known_args` reads `--config`, the file's
    values become parser *defaults*, pass 2 re-parses so explicit flags win.
    `--config PATH` added to the shared parser (wizard included via
    `_build_arg_parser`).
  - **`find_config()` (implemented + wired this pass).** Discovers `./pasyans.toml`
    in the CWD only (no upward search, no `pyproject.toml` support — that was a
    misremembering); `parse_args` calls it only when no `--config` is given, so an
    explicit `--config` always wins and discovery is skipped entirely when one is
    set. Verified live: discovered `seed=7`; `--config other.toml` → seed=9
    (discovery skipped); `--seed 42` beats discovered config.
  - **load_config mypy issue (resolved).** The `[pasyans]` unwrap rebound the
    local to `Any`; fixed by the `isinstance(table, dict)` narrowing above so it
    stays `dict[str, object]`. `pasyans/config.py` is clean even under `mypy
    --strict` (remaining strict errors are pre-existing untyped PIL/numpy calls in
    `deck.py`/`model.py`/`webserver.py`, kept at non-strict by design).
  - **Dead `log` key (found + fixed).** Phase 6.2 left `args.log` parsed but
    consumed nowhere (`configure_logging()` called with no level; no `--log`
    flag) while `config.py` documented `log = "debug"`. Added `level_from_name()`
    to `log.py` (case/whitespace-tolerant, unknown/empty→default so a bad value
    can't crash startup), a `--log {debug,info,warning,error}` flag (default
    `info`), and wired `configure_logging(level_from_name(args.log))` in the
    wizard. Verified: default→INFO, config `log=debug`→DEBUG, `--log error`
    overrides→ERROR, bad value→INFO.
  - ✅ **`rows`/`cols` defect (fixed).** The old `apply_config_defaults` routed any
    `rows`/`cols` key through `_convert_grid`, which *required* a `[r, c]` pair and
    assigned the whole tuple to that single dest — so plain `rows = 4`/`cols = 6`
    (matching the int flags) were rejected, and `rows = [4, 6]` set `args.rows` to a
    tuple (the GUI does `GRID_ROWS = args.rows`). Fixed by going with a dedicated
    `grid = [r, c]` key: it expands to `applied["rows"]`/`applied["cols"]` as ints, and
    `rows`/`cols` now flow through the generic path as ordinary int dests.
    `_convert_grid` is retained but now only serves the `grid` key (error message
    updated). Verified live: `grid=[4,6]`→4×6, `rows=4/cols=6`→4×6, `--rows 9` overrides
    a config grid, bad `grid="10x6"` degrades to built-ins. Rewrote the old
    `test_apply_grid_pair_converted` (which had encoded the buggy tuple behaviour).
  - `make check` green: lint.sh exit 0 (pyflakes/ruff/format/mypy over 11 files,
    check_js); 161 passed, 1 skipped (config/log/discovery/grid tests in
    `utils/tests/test_config.py`).

## Progress log — Phase 6 web-bridge automation

- **Phase 6 web-bridge: automated backlog complete.** Closed the two "untested
  web-bridge paths" and automated the automatable half of the "friend-view manual
  launch checks" (commit `60bfe8f` + this pass):
  - Multi-client reply isolation — `test_replies_are_isolated_per_client` (store-level,
    per-token queues never cross) and `test_operator_reply_is_per_client_over_sse`
    (two live SSE streams each drain only their own token).
  - Blocked IP — `test_blocked_ip_connection_is_dropped`. Correction: a blocked IP is
    silently dropped (no HTTP response), so there is no `reason` body over HTTP; the
    `"blocked"` branch of `_auth_reason` is unreachable over HTTP (left as defensive).
  - Pairing survives a restart — `test_approved_client_survives_server_restart`: the
    in-memory `PairingStore` is reused across a server restart, so an approved token
    stays valid on a fresh server (new port). This is the real semantics of the plan's
    "pairing survives" check (there is no disk persistence).
  - Friend-view structure — `test_friend_view_page_has_reply_and_details_panes`: the
    served friend-view page ships the `#opmsg` (operator-reply) and `#details` panes.
  - **Correction (my earlier error):** I had flagged the operator *recent-clicks pane +
    reply button* as a "feature gap / no UI anywhere." That was **wrong** — an incomplete
    search that grepped only `pasyans4.py`/`pasyans-wizard.py` and missed `pasyans/gui_dialogs.py`.
    The panel exists: `open_pairing_dialog` there builds a "Recent clicks" feed and a reply
    entry + Reply button (`_send_reply` → `store.queue_reply(target)`, retargeted to the
    most-recent clicker by `_poll_clicks`). Its store contract is tested; its pure logic is
    now extracted + tested (see the refactor entry below); only the Tk `Toplevel` glue
    remains a manual launch check.
  - `make check` green: lint.sh exit 0; 167 passed, 1 skipped. Web-bridge file stable
    across repeated runs (SSE timing OK).

- **Entry-point smoke test** — `utils/tests/test_entrypoint.py` imports `pasyans4`
  headlessly (Tk is only built inside `main()`) and asserts `main` is callable. The
  shipped script is `pypasyans = "pasyans4:main"`, which is excluded from mypy and only
  *parsed* (not executed) by the linters, so this catches import-time breakage that
  would otherwise surface only at launch. Suite now 168 passed, 1 skipped.


## Progress log — operator friend-view dialog: extract pure logic (testability)

- **Refactor — `pasyans/gui_dialogs.py`:** lifted the operator friend-view dialog's
  pure logic out of the `Toplevel`-building `open_pairing_dialog` into module-level,
  headlessly-testable functions:
  - `format_time(ts)` — the `HH:MM:SS` stamp (was the nested `_fmt_time`), now shared by
    the client list and the click feed.
  - `format_click_line(event)` — one Recent-clicks feed line, using the event's
    wall-clock `ts` (not the monotonic `seq`).
  - `next_reply_target(events)` — `(token, name)` of the newest clicker, or `None` when
    there are no events; `_poll_clicks` now retargets the reply through it.
  `_refresh` and `_poll_clicks` were rewired to call these; behaviour is unchanged. The
  functions are duck-typed (return-annotated only) to match the module's existing style
  and avoid a new import.
- **Tests — `utils/tests/test_gui_dialogs.py`** (new, headless): `format_time` matches
  local `strftime`; `format_click_line` uses `ts` not `seq` and the exact spacing;
  `next_reply_target` returns `None` on empty and the most-recent clicker otherwise.
- **What this changes about the manual check:** the dialog's *logic* (feed formatting +
  reply targeting) is now covered in CI; only the thin Tk glue (window build, the
  `_send_reply` button wiring) stays a manual launch check.
- `make check` green: lint.sh exit 0 (pyflakes/ruff/format/mypy over 30 files, check_js);
  172 passed, 1 skipped (+4).
