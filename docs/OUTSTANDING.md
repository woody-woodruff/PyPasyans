# Outstanding Work — PyPasyans

**Version:** 0.10.0
**Last updated:** 2026-12-12 (HEAD `ce650c4`; backlog re-checked against the code -- the wizard was diffed against the live parser and two stale claims here were retired, see below; docs-vs-reality audit pass: `PLAN-backs.md` and `PROGRESS-refactor.md` moved to `docs/archive/`)
**Status:** released as **v0.10.0** (2026‑12‑09, tag `v0.10.0`; previous release **v0.9.0**, 2026‑12‑03) — all gates green. **▶ In progress = Bucket B (Phase 3c, `AppController`)** — increments 2‑13 are landed (controller pump, shell construction, web‑bridge startup, the body panel via `app.build_body()`, floating separator/control‑bar rows, the status bar via `app.build_status_bar()`, canvas embedding via `app.attach_content_to_canvas()`, the window‑close hook, the debug panel via `app.build_debug_panel()`, the session‑lifecycle widgets and the pre‑flight image seams (`build_base_images`, `paint_rotation`, `compose_match_face`), plus five pieces lifted out of `run()`: four on 2026-12-10 -- `build_game_state`, `resolve_backs`, `build_board`, `enable_web_bridge` -- and `run_gui_loop` on 2026-12-11, which took the mainloop and its teardown with it; each with tests it never had). What is actually left there differs from what this file used to claim: `main()` has no nested functions and no pump armings left inline, and the wizard shares no helpers with `pasyans4.py`. The remaining work is measured and sequenced in `PLAN-modular-event-loop-refactor.md` → *Remaining increments*. Landed since the last pass: animated card backs on the Tk board, a card-back picker in the setup wizard, corrupt image files no longer aborting startup (new `pasyans/imageio.py` decode seam, see 🔴), and `make gui-smoke` -- the first thing in this repo that runs `main()` end to end. Then the wrap‑up of Bucket B: dead `global` declarations pruned (`fc7ffb3`), `--list-sources` / `--dump-cards` moved to `pasyans/app.py` (`7aa186c`), deck and asset preparation extracted as `app.prepare_deck` returning a `PreparedDeck` (`b88a026`), and `run(args)` made the entry point with `main()` reduced to parsing argv (`d360657`). **▶ Next = the rest of the Tk tail** — the back half of `run()` (roughly from 1017 down as of `857759c`): the reveal/click/reset closures over shared board state, the bridge hand-off, the show-before-first-draw ordering and the pump wiring; the loading overlay and status-bar wiring have since landed (`app.prepare_board_art`, `app.build_status_bar`). **Tk Tail T1 landed (`ce650c4`, 2026-12-12):** `app.GuiState` (frozen dataclass: model, faces, pimages, slot_images, card_size, mat_border, nat_border) is built in `run()` right after the board and passed explicitly through the whole paint chain -- twelve callbacks including `click_card`, `repaint_after_remote_change` and `_face_pump` no longer read those globals; wiring binds it via lambdas/partials. Remaining slices, each ending green suite + gui-smoke: **T2 landed (`36522bc`, 2026-12-13):** the status/reporting cluster moved onto `GuiState` fields (`seed_var`, `status_msg/revealed/matches`) and `_update_status`/`_debug_dump` became state-taking functions. Remaining slices follow the numbered plan at `.scratch/claude-plan-pasyans4-decomposition.md`: **T3** the save path (`save_session`, `_save_path`), **T4** the bridge/app cluster (`_bridge`, `_app`, `_stamp_version`, `_request_face` + face-worker state, loading overlay, `enable_web_bridge` sinks), **T5** delete the module globals and the `global` block in `run()`, extend the AST guard. The globals stay populated until T4 because unmigrated readers still share the same objects. Sequencing lives in PLAN §14 step 5.
**Current gate baseline (re-measured 2026-12-11 at `857759c`):** `bash lint.sh` clean -- pyflakes, ruff lint, ruff format, `mypy` Success over **64 source files**, `node --check` OK; `make test` → **518 passed, 1 skipped** (the suite is run with plain `python -m pytest`: there is no `utils/run_tests.py`, contrary to an earlier note here), package coverage **88%**.

This is the consolidated “what’s left” list, gathered from `archive/PROGRESS-refactor.md`, `PLAN-modular-event-loop-refactor.md`, `PLAN-mypy-full-typing.md`, `archive/PLAN-backs.md`,
`TODO-Backlog.md`, and the code itself. Each item notes its source so you can drill in.
Tick boxes as work lands; move finished items to `docs/archive/`.

---

## 🔴 Correctness / must‑do

- [x] **B1 — Duplicate `DeckError` classes.** Resolved: one canonical
	`pasyans.errors.DeckError(PasyansError, ValueError)` (exported from `__init__.py`, raised by
	`deck.py`); `compose.py` now imports it (`from .errors import DeckError`) rather than defining
	its own, so callers catch a single type. *Source: `TODO-Backlog.md` §B1.*
- [x] **Owner GUI re‑smoke of the unified pump (steps a/b).** The launch `NameError` was
	fixed (`0c2202e`) and guarded by an AST test, but the end‑to‑end smoke has **not been
	re‑run since**. Confirm before starting Phase 3c: browser click → repaint over SSE, and
	desktop button clicks stay instant. *Source: `archive/PROGRESS-refactor.md` verification note.* **Confirmed passing by the owner 2026-12-04** (browser click → SSE repaint + desktop clicks instant) — so the Phase 3c prerequisite is met and Bucket B is unblocked.
- [x] **Close the `pasyans4` coverage blind spot — DONE 2026-12-05.** Both entry‑point scripts
	are now measured and gated. Root cause of the original block was **not** missing tests but a
	config bug: listing `pasyans4.py` in `[tool.coverage.run] source` makes pytest‑cov re‑execute
	it during plugin init, which loads numpy's C extension twice and kills *every* collection with
	`ImportError: duplicate 'TYPE' in 'numpy._core.multiarray'`. Fix: use
	`include = ["pasyans/*", "pasyans4.py", "pasyans-wizard.py"]` instead of `source` (see the
	warning in `AGENTS.md` §2). `make test` now enforces `pasyans/*` ≥84% **and** entry points
	≥20%; current figures 86% / 22%. New guards added alongside: `utils/tests/test_wizard.py`
	(17 tests over the wizard's pure helpers) and `test_app.py::test_build_body_widgets_populates_the_shell`
	(exercises `build_body_widgets` through `app.start()`). What remains uncovered is Tk widget
	callback bodies and server bootstrap — reachable only once Phase 3d moves them into `pasyans/`.
	- **Progress (extracted):** `_apply_command`, `_dispatch_commands` and the browser-click
	  drain (`drain_pairing_clicks`) now live in `pasyans/pump.py` (typed, unit-tested with
	  stubbed sinks -- dispatcher FIFO ordering + command->action mapping are covered).
	  Remaining: the Tk-side pump schedulers in `pasyans4.py` (`_face_pump`, always on; `_event_pump`, scheduled only while a browser bridge is up) move out under **Bucket B / Phase 3c** (see below) -- they touch GUI state, so they close only via the smoke-checked refactor.

- [x] **Corrupt image files abort startup with a traceback — DONE 2026‑12‑06.** PIL decides what
	a file *is* from its magic bytes and only touches the pixel data later, so a truncated or
	mislabelled picture passed to `--slot-img-file` sailed through argument handling and died partway
	through building the board. New seam `pasyans/imageio.py` splits the one question ("can this
	picture actually be used?") into the two policies that were being conflated: `open_rgb(path)`
	decodes fully and folds every failure mode — missing file, unidentifiable bytes, a header lying
	about how much data follows — into a single `ImageReadError(PasyansError, ValueError)` naming the
	path, while `readable(path)` answers the same question with a bool, never raises, and seeks to the
	**last** declared frame because callers like `backs._read_asset` go on to walk `n_frames`. Startup
	calls `require_readable()` on slot art inside the existing argument block, so a bad path now exits
	2 with `error: --slot-img-file: <path>: …` **before** `tk.Tk()`, and `imageio.readable` is what
	`backs._read_asset` consults instead of trusting an extension. The shipped `pasyans/web/favicon.ico`
	is the live regression — PIL opens it cheerfully, then dies on load — and stays in-tree as evidence
	rather than an imagined fixture. L5 extended to admit `imageio.py`; `cli.py` stays headless and
	decodes nothing itself. **Follow-up 2026-12-08:** added `iter_frames(path, mode="RGB")`, which decodes **every** frame
	together with its duration, where `open_rgb` reads only frame 0. Both share one private reader and
	both raise `ImageReadError`; they differ because a file being *checked* should fail wide and quiet
	(`readable` still seeks to the last declared frame and swallows whatever PIL invents), while a file
	whose artwork the player chose must yield its whole animation or say so loudly. `backs._read_asset`
	now goes through `iter_frames`, so an animated back arrives fully decoded rather than as a first
	frame plus a promise. Covered by 17 tests in `utils/tests/test_imageio.py`.

## 🟠 Modular refactor (remaining)

- [ ] **Finish the event‑loop refactor** (`docs/PLAN-modular-event-loop-refactor.md`). Done so far: Phases 0–2, Phase 3a (unified `_event_pump`), Phase 3b (`pasyans/pump.py` command seam) and **Phase 3c increments 2–5, all ✅ DONE 2026-12-04**. Increment 2 — `AppController` (`9bae537`, `1e13f49`): the Tk pump now lives in `pasyans/app.py::AppController` as one ordered `step()` (publish queued browser clicks → drain FIFO through injected sinks → version‑guarded reconcile), built by `start_bridge()` together with the server, store and bus it owns (there is no `_bus` global any more). `pasyans4._event_pump` only runs the step and re‑arms; the six scattered `_last_version["v"] = model.version` stamps route through one `_stamp_version()` helper; the legacy dual loops, their `PASYANS_LEGACY_LOOPS=1` escape hatch and `_apply_command` / `_dispatch_commands` are deleted (−55 lines in the front‑end). Authoritative spec stays `docs/PLAN-modular-event-loop-refactor.md`: §2 *target architecture*, **§10 monolith teardown map**.
	- **The "Step 0" this entry used to point at does not exist in the spec** (`grep -n 'Step 0' docs/PLAN-modular-event-loop-refactor.md` comes back empty — it was written into an earlier handoff, and it did not match the code either). It asked to extract `click_card` + `reset_cards` decision logic into a headless `pasyans/clicks.py`; both were *already* thin adapters delegating every mutation to `model.click()` / `model.reset()`, whose logic is headless at 100% coverage. A new module would have been a pass-through with nothing pure left to test. Trust §2's increment list as the work queue; do not re-litigate `clicks.py` unless real branching moves out of `BoardModel`.
	- **Increment 4 — `build_shell` + `Bridge`** (`b1c350d`): window chrome (title/geometry/icon, style tables, menu bar, board frame, rule label, separator) is built by `pasyans.app.build_shell`, and the web bridge's Tk handles are confined to one object, `pasyans.app.Bridge`, created by `start_bridge` only when `--port` is given.
	- **Increment 5 — `build_body`**: the card grid, the separator under it and the eight control‑bar buttons are built by `pasyans.app.build_body`, which takes its commands as a `BodyCallbacks` bundle so game logic stays in `pasyans4`. `Details`/`Friends` keep their disabled‑but‑present behaviour without a definitions CSV or a bridge. `main()` goes 586 → 551 lines; seven new tests cover cell coordinates, void cursors and both feature‑gating paths.
		- **Fixed in increment 6** (`--rows`/`--cols` now float): the rule sits at row `rows` and the control bar at `rows + 1`, both derived from the grid height, and `BodyWidgets.control_row` lets anything stacked underneath (the debug panel) derive its own row instead of repeating the arithmetic. Default layout is byte‑identical — snapshot diff at `--seed 1234 --debug` unchanged across all 51 widgets — while `--rows 8 --cols 4` went from four card cells painted *underneath* the control bar to zero overlaps.
		- **Fixed in increment 7** (the status bar no longer belongs to the entry point): the bottom strip — frame, hairline rule, three `textvariable` labels and the indeterminate progress bar — is built by `pasyans.app.build_status_bar()` and handed back as a `StatusBar` dataclass, leaving `pasyans4.py` to wire values into callbacks. Two quirks are preserved deliberately: the hairline hangs off `root` rather than off the strip, and the progress bar is built *unmanaged* because `_show_loading()`/`_hide_loading()` pack and forget it on demand.
		- **Fixed in increment 8** (the last of the canvas/close wiring left in the entry point): embedding the finished body in the scrolling canvas is `pasyans.app.attach_content_to_canvas()`, and `build_shell()` now takes *on_close*, which becomes `WM_DELETE_WINDOW`. The second half is a behaviour fix rather than a move — Tk's own default for that protocol destroys the root outright, so until now closing the window from the title bar skipped the Quit button's clean‑exit path (`quit_clicked`) entirely.
		- **Incidental fix in increment 6 (`fix(gui)`)**: the two separators were pinned to fixed rows while the control bar floated on `rowconfigure(weight=1)`, so resizing the window slid them off each other — one gained a stray gap, the other lost its line. Both now take the row the body hands back (`BodyWidgets.control_row`).
		- **Increment 9 — `build_debug_panel`**: the debug transcript moves into `pasyans/app.py`. It also stops building an unplaced `Text` when `--debug` was not passed — previously one was created on every launch and dropped, leaving a phantom child in the widget tree; returning `None` is what keeps `_debug_dump()` quiet. Placement still comes from `BodyWidgets.control_row + 2`.
	- **Remaining work in this area**, measured rather than guessed: **(a)** `run()` is 155 non-blank lines and builds no widgets -- `build_shell`, `build_status_bar`, `build_game_state`, `prepare_deck`, `run_cli_mode`, `prepare_board_art` and `build_board` are each one call. What is left inside it is *wiring*: the module-global declaration, the reveal/click/reset closures that share board state, the bridge hand-off and the show-before-first-draw ordering. Those closures are why the next step is a GUI-state object rather than another wrapper -- seven values cross between them, so extracting any one of them means passing most of the others. **(b)** The dead-field census still stands: `GameState` carries fields nothing reads, `StatusBar.seed_var` is written by `build_shell` and read by nobody. **(c)** Annotations on the extracted helpers are now complete enough that `mypy` runs clean over all 64 files, so the old "annotations missing" caveat is gone.
	- **Increment 10 — board labels and the busy bar** (`1af732b`): `render_label_table` gained a `start_row`, which is what let `show_match_details` hand over its cell-by-cell loop; `app.clear_labels` replaces `zap_labels`; `show_busy` / `clear_busy` take the `StatusBar`. `_show_loading` / `_hide_loading` are two lines each. **This fixed a live bug**: they drove module globals `_progress` / `_status_frame`, and `main()` never assigned `_progress` — it lives on the `StatusBar` now — so every caller dutifully started and stopped an indeterminate bar that was never created, and the busy overlay silently did nothing for card-image generation and deck loading. The status-bar text/count variables stay as module-level aliases because callbacks reach them without a shell handle. New tests pin two rows per pair starting below the cards, that clearing removes only labels and not buttons, and that the busy bar appears with its reason and hides again.
	- [x] **Increment 11 — pre-flight image seams extracted** (2026-12-08, commit `3ae3286`). `main()`'s image-loading block became `app.build_base_images(...)` (per-slot PhotoImages plus the `...` loading overlay), `show_card_rot` delegates to `app.paint_rotation`, and `set_bttn_clrs` keeps only the sign-encoding bookkeeping while pasting what `app.compose_match_face` returns. Porting against HEAD caught two misremembered quirks before they could ship: the natural ring *is* painted -- in `NATURAL_COLOR`, just inside the mat border -- and the canvas fill keys off `match_count` with fallback `(200, 200, 200)`. New `utils/tests/test_gui_images.py`: three headless cases pin the compositing geometry (fill, ring, face insets, rotation sensitivity); the two PhotoImage cases run only when a display is reachable. `make check` green both ways; 433 passed / 1 skipped; package TOTAL 88%, entry points 27%.

	- [x] **Increment 12 — pre-flight diagnostics extracted; a dead duplicate removed** (2026-12-08). `_diag_self_test` moved verbatim into `app.run_self_test(...)`: the module globals it read (`compositor.plan`, `card_list`, `card_defs`, `DECK_SIZE`, `GRID_SIZE`) arrive as keyword arguments instead, which makes the whole nine-check battery runnable headless for the first time — `test_app.py` now pins both the all-None failure path and a full-deck pass against the `LoremIpsoCards` fixtures. The `--dry-run` report became `app.format_dry_run_lines(plan, seed)` returning printable lines. While extracting, a second `if args.dry_run:` block surfaced further down `main()` — unreachable (the first block always raises `SystemExit(0)`) and referencing names that no longer exist anywhere (`build_plan`, `plan_file`); deleted, along with the now-unassigned `flat` / `ids` entries in main's `global` statement and the orphaned `ImageDraw` import. `main()` is 411 lines.

	- [x] **Increment 13 — pre-flight flags pinned in-process** (2026-12-08). Five new `test_entrypoint.py` cases call `pasyans4.main()` directly with monkeypatched argv — every pre-flight flag exits before `build_shell`, so they run headless and count toward entry-point coverage: `pasyans4.py` jumped 19% → 31%, the combined entry-point measure is 22%. Along the way a genuine suite-isolation bug surfaced: importing the entry point runs `configure_logging()`, whose `_pasyans_configured` idempotence flag then leaked into `test_log.py` and made its `configure_logging` calls silently short-circuit. The fixture now resets the flag, and `_run_main` snapshots/restores logging handlers around each `main()` call.

**Corrections from measuring (2026-12-09).** Three claims in this section had quietly gone stale, and one thing worth more than any of them turned up. Measured against `pasyans4.py` as committed -- AST analysis of `main()`, plus coverage data from a real launch:

* **The entry body is `run(args)`: 246 lines / 47 top-level statements** (lines 907-1152 as of `d360657`), and `main()` is a seven-line wrapper that parses argv and calls it. It measured 424 lines / 146 statements before the deck-prep and CLI-mode extractions. It holds **zero nested functions**. The closure-capture problem warned about above no longer exists: nothing inside `main()` captures locals any more, so every contiguous block is a candidate for a plain move.
* **No pump armings remain inline.** Signal handlers, face-pump arming and bridge startup are three calls (`_arm_signal_handlers()`, `_face_pump()`, an `if args.port is not None:` block). Nothing is waiting on "the two one-line pump armings".
* **The wizard duplicates nothing.** `pasyans-wizard.py` shares only the name `main` with `pasyans4.py`; its helpers (`_require_int`, `build_argv`, `find_output_dirs`, `find_source_dirs`, `looks_like_sources_dir`) exist nowhere else. There is no de-duplication job here.
* **Annotations are done**: `pyproject.toml` enforces `disallow_untyped_defs` on both scripts and mypy passes clean.
* **The `global` statement is still the largest single object in the entry body**: lines 916-939, **24 lines declaring 23 unique names**. Measured properly (a name must stay only if the body writes it *and* another scope resolves it at module level), **22 are required** and exactly one -- `plan` -- can be dropped outright and become an ordinary local with identical behaviour. It measured 49 lines / 50 names, 24 required and 26 droppable, until the drop pass (`fc7ffb3`) and the deck-prep extraction (`b88a026`) trimmed it. `compositor` is the trap: it looks droppable, but `_debug_dump` reaches it through `globals().get("compositor")`. Naive name-scanning misleads here too -- it counts names that merely appear elsewhere; the tool uses `symtable`. Full list and method in `PLAN-modular-event-loop-refactor.md` §14.
* **✅ Resolved 2026-12-09: `_shutdown_bridge()` never ran.** It was real: `quit_clicked()` ended in `root.destroy(); sys.exit(69)`, whose `SystemExit` unwound past `root.mainloop()`, leaving the call at the end of `main()` unreachable on every quit path -- close box, Quit button, SIGTERM alike. Owner chose "call it from `quit_clicked`": `quit_clicked()` now stops the bridge first, then destroys and exits, and the call at the end of `main()` stays as an idempotent fallback for any other return route. Signal handlers were moved onto the same path rather than left to unwind on their own (SIGINT keeps its raw handler only until the mainloop starts, where `root.after` would raise). Documented in `docs/TechDesign/04-Web-Bridge-Server.md` §11; asserted by `utils/tests/test_entrypoint.py` (stop before destroy) and observed by `make gui-smoke`, which prints `[gui-smoke] teardown: shutdown -> close -> destroy`. Note the design docs had been restructured since this item was written and the old shutdown paragraph had been dropped entirely -- §11 restores it.
* **🔴 `make test` could not pass.** Its coverage-floor check built a Python one-liner by nesting `python3 -c "..."` inside another `-c "..."`, so the shell handed Python text starting `floor=python3 -c ...` -- a guaranteed `SyntaxError` after every green pytest run. Any "all gates green" claim made against it was really about `pytest` alone. Fixed by deleting the bespoke check: coverage enforces `fail_under` from `pyproject.toml` itself and exits non-zero (verified both ways -- exit 2 when forced above the actual figure, exit 0 normally). Same class of problem as the docs drift above: the gate itself had quietly stopped meaning anything.
* **New safety net:** `make gui-smoke` (`utils/gui_smoke.sh`) launches the real app, waits for `/health`, probes an operator route over HTTP, then sends SIGTERM and asserts the intended exit code (69 -- `quit_clicked`'s own `sys.exit`). It opens a window for a few seconds, so it stays out of `make check`. What it buys, measured: statements executed inside `main()` go from **49/146 (33%)** under pytest alone to **90/146 (61%)** with pytest plus one launch, and the deepest executed line moves from 1150 to 1333. Run it before and after any edit inside `main()`.

	- **Verification limit worth knowing before you touch this area**: this checkout has no `data/` directory and no `RGTCards.csv` anywhere, so `card_defs` is always `None` here and the details table is never populated. Pressing Details headlessly runs the whole path clean, but pixel-for-pixel equivalence of that table cannot be checked on this machine — only the startup tree can (`utils/ui_snapshot.py`, byte-identical across increments 9 and 10 by stash-and-rerun comparison). Any claim about rendered match details needs a machine with real source images.
	- **Gate baseline at increment 10:** `make check` green · pyflakes/ruff/mypy clean (mypy over 54 source files) · **326 passed / 1 skipped** (was 290 before the extraction series; every increment added tests rather than trading them away).
	- **Phase 5U — Entry-point scripts**: `pasyans4.py` and `pasyans-wizard.py` are analysed under the same *strict signatures* rule as the package (`disallow_untyped_defs` / `disallow_incomplete_defs`). Every definition in both files is now annotated — measured 0 unannotated definitions outside `utils/tests/` across all 54 checked files — so `make lint` fails if either script loses a signature. The last ones closed were `_signal_handler`, the wizard's fourteen UI helpers, and the two `lambda e, v=var:` bindings mypy could not infer (replaced by a shared `WizardApp._bind_selection` with a nested `def on_select(event: tk.Event[tk.Misc]) -> None`). All the per-file error-code relaxations they used to need (`attr-defined`, `union-attr`, `arg-type`, `misc`) are retired; the grid-kwargs dict that caused the `arg-type`s is declared `pad: dict[str, Any]` because it holds ints *and* sticky strings.
		- **Three real defects found while typing the wizard**, not cosmetics: `_combo_row` was reached with a plain `StringVar` (split axis) while its body assumed the `_Choice` API, so the preset-less path would have raised `AttributeError` on `.on_selected` — the parameter is `tk.StringVar` now, guarded by `isinstance`; `CARDS_PRESETS` mixes `"auto"` with ints and inferred `list[object]`, which no longer fits `_int_choice` — declared `list[int | str]`; and `_require_int` parsed an int then returned `None`, forcing callers to re-parse an `object` — it returns the parsed `int` now and rejects non-integral input explicitly instead of leaning on `int(object)` raising `TypeError`. Behaviour change worth knowing: `"2.7"` used to truncate to `2`, now raises `ConfigError`, which is what its own docstring always promised.
		- **Still open, deliberately**: `disable_error_code = ["name-defined"]` for these two modules (the only error code disabled anywhere in the repo). It covers 320 hits, all in `pasyans4.py`, which populates `globals()` at runtime so its own module-level names stay invisible to static analysis — God-object state, not missing types. Retiring it means moving that state onto an object (the modular-refactor plan), not annotating. `utils/tests/` keeps 322 unannotated definitions across 25 modules whose override carries only `ignore_missing_imports`: annotating test bodies is high-churn, low-value, and CI does not gate on it. Seven inline `# type: ignore`s remain, all for attributes assigned at runtime onto third-party objects (`httpd._start_time`, `httpd._pasyans_thread`, `root._pasyans_configured`, `ws.server`) plus one `union-attr` where a callback is scheduled only while the bridge exists.
		- **Already enforced elsewhere**: `warn_unused_ignores = true` is global, so any of those seven going stale fails the build; `pasyans/*` stays strict via `[[tool.mypy.overrides]] module = ["pasyans", "pasyans.*"]`. `pyproject.toml` has four override blocks in total — the strict package block, one for the `tools/` scripts, one for the two entry points, one listing the 25 test modules — each named explicitly, none relying on wildcards.
		- **Fixed alongside**: `pasyans/log.py` carried unreachable duplicate statements after an early `return` (dead since the single-owner refactor); removed, leaving the idempotence flag set once.
- [x] **Widget fields nobody reads any more** — *resolved 2026‑12‑07* by taking option 1 (drop the field, let the tests find their widgets): `separator`, `reset`, `zero`, `matches`, `quit` and `save` are gone from `BodyWidgets`, and `rule` from `StatusBar`; the widget-tree tests locate them through the `_content` / `_control` / `_separator` / `_rule` helpers in `utils/tests/test_gui_shell.py`. `details` and `friends` stay -- both have real production readers (`set_feature_state` greys them), as does `UiShell.canvas` (`attach_content_to_canvas`). One trap surfaced on the way: `build_body` writes into the shell's single `content_frame`, so rebuilding accumulates widgets inside one frame -- the test helpers deliberately take the newest match. `BodyWidgets.open_session` had already been cleared earlier the same day.
- [x] **Coverage cannot see the entry point.** `[tool.coverage.run] source = ["pasyans"]`, so `pasyans4.py` — the Tk front end, ~1500 lines — is not measured at all, while everything under `pasyans/` reports honestly (`app.py` 100%). Adding it to `source` would currently report near-zero and hide real progress behind noise. What makes it measurable is being able to call entry-point functions in a test, and the blocker found when trying: most of their state (`root`, `frm`, `model`, `card_defs`, `_seed_var`) exists only as module globals assigned inside `main()`, and `show_match_details` repaints the entire board — it calls `model.find_matches()` and then `show_card_rot()` for every cell, needing `model.rots` plus loaded card images — so a test of the details table turns into a stub farm. Extract image loading and the rotation repaint the way the rest has been extracted, then a handful of entry-point functions become directly testable and coverage can include the file. *(resolved 2026-12-08)* Both halves landed: the image seams moved into `pasyans/app.py` in increment 11 below, and measurement now reaches the entry points -- pytest-cov re-runs each one under `include=` (not `source=`, which silently wins over `include`), gated at ≥20% beside the package's ≥84%; today 27% entry / 88% package TOTAL. What still resists coverage is state that needs a live Tk root or lives inline in `main()`.

- [x] **Take face composition off the Tk main thread.** Done on 2026‑12‑07, both halves. `FaceStore.ensure()` composes under a separate `_compose_lock`, so `get()` and `source_of()` answer immediately (order is always `_compose_lock` → `_lock`). On top of it, `pasyans.faces.FaceWorker` owns one daemon worker thread over a request queue; `main()` builds it next to `_faces` and `_face_pump` drains finished faces inside the existing event pump, so publishing stays on the Tk thread. Both synchronous callers are gone: `click_card` and `repaint_after_remote_change` go through `_request_face()`, which queues the card index, puts the loading overlay on the slot and remembers the cell in `_waiting_faces`; when the face lands `_paint_ready_faces()` draws it, drops the busy bar once nothing waits any more, and bumps the board version so browsers fetch the real PNG instead of a 404. A card whose composite raises logs its reason and keeps the overlay as an honest marker; slots whose card moved mid‑composite are dropped, not chased (the face stays cached and valid for the life of the process -- there is no invalidation rule to need). The worker is a daemon because a half‑composed face is worthless across a shutdown.

### Small code nits (fold into the next touching change)
- [x] Both nits cleared 2026‑12‑07: the stale “pairing page only / board view added in
	Phase 2” block above the HTTP layer was dropped (“Routes served today” up top already
	described reality), and the dead-local-assignment ``.. todo::`` in ``match_cards`` went
	with it — the copies it described are long gone from the body.

- [x] **Increment 12 — the last two inline blocks in `run()` extracted** (2026-12-11, commits `dae1fd1`, `857759c`).
	`app.run_cli_mode(args, deck)` owns the four diagnostic modes that used to be an if-chain, and
	`app.prepare_board_art(args, *, root, slot_images, card_size, rows, cols, showing_back)` owns the three-step
	board-art tail -- resolve which backs to use, composite every slot under the loading overlay, start the cycling
	animation -- returning a `BoardArt(pimages, assigner, overlay)`. Both orders were load-bearing and both are now
	documented where they can't be reordered by accident: animating before compositing repaints slots still under the
	overlay, and not animating before the first real draw leaves a face-down slot static when the player first sees it.
	`resolve_backs` / `build_base_images` / `start_back_animation` dropped out of `pasyans4.py`'s imports with it.
	Evidence beyond the tests: the GUI boots with stderr byte-identical to `HEAD~1` modulo the random seed, so the boot
	path really is behaviour-preserving.
### The launcher (`pasyans-wizard.py`) against the engine's CLI

- [x] **Checked for drift** (2026-12-11): argv built across every mode × back-mode × split-axis combination (45 builds,
	20 distinct option strings) and fed to the live `build_parser()`. **No flag the wizard emits is unknown to the
	parser**, and a fully-populated command line lands on the intended `dest`s. What was wrong was information: the
	`--void` field gave no format hint while the engine parses that string with `json.loads`, so typing the natural
	`0,0` launched a child that died instantly on argparse's `Extra data` error. The entry now shows the JSON form
	next to itself and `build_argv`'s docstring lists every key `_collect` sends, including the ten it had omitted.
- [ ] **Engine flags the launcher never exposes**, if anyone wants them from the GUI rather than a terminal:
	`--back-seed` (the reproducibility knob whose value the boot line prints), `--config`, `--log`, `--log-back-candidate`,
	`--session-ttl`, `--no-card-back-images`, and the short aliases `-b` / `-s`. Deliberate omission so far -- the wizard
	covers common options -- but `--back-seed` is the one worth reconsidering, because a procedural back the user cannot
	repeat is a bug report waiting to happen.
- [x] **Retired claim**: this file used to say the wizard "duplicates four of these helpers instead of importing them".
	It does not -- its `_Choice` / `_combo_row` / `_dir_row` are form widgets with no counterpart in `pasyans/app.py`, and
	it has no status bar, busy bar or label table at all. Nothing shared, nothing to consolidate.

## 🟡 Features / product backlog (open)

- [ ] **Animated GIFs on the Tk side — card *faces*.** Backs animate now (below). Faces cannot: the
 	composition path hands every card exactly one image (`FaceStore.ensure` → compositor → one
 	`PhotoImage`), so any animation in a face file is gone before painting rather than frozen at paint
 	time. Making faces move therefore means carrying frames through composition, not reusing what backs
 	now do — bigger than the back work, and unmeasured against how long composing one face takes.
	**DONE 2026-12-08 — animated backs now move in Tk.** Decoding was the blocker and it has gone
	(`iter_frames`), `backs.BackAsset` answers timing questions directly (`frame_durations_ms`,
	`total_duration_ms`, `next_frame_delay_ms`, `frame_index_at(elapsed_ms)` — pure functions over frames
	already in memory), and `app.start_back_animation` puts them on a `root.after()` timer wired from
	`main()`. What made it safe rather than frightening was discovering no coverage bookkeeping was needed
	at all: a slot displays its back exactly when `spread == UNSET_CARD`, and every site that pastes over a
	slot does so only once a card is there, so live board state already answers "may I repaint this?" — which
	is why the timer takes a `showing_back` predicate instead of tracking three paint sites. A slot whose
	card leaves therefore resumes by itself, at whatever frame the clock says is due.
	Two details worth remembering. It idles at `_IDLE_TICK_MS` while every animation is hidden, because
	returning `0` and rescheduling immediately would spin the mainloop. And it catches nothing: quitting
	destroys the root and exits in the same breath, and touching a destroyed interpreter segfaults rather
	than raising, so a defensive `except TclError` would have been theatre — measured, not assumed.
	Verified by reading real pixels out of real `PhotoImage` objects: a three-frame GIF cycles at precisely
	its declared 60/70/90 ms boundaries, and stays bit-for-bit still across 18 samples once something covers
	the slot. Motion and protection are proven; how the motion *looks* has had no human eye.
- [x] **Restore `run_gate.sh` or stop citing it** ✅ CLOSED 2026-12-09 without needing either fix: `grep -rn run_gate *.md docs/*.md` now matches only this entry, so AGENTS.md no longer cites the missing wrapper -- the citation was removed at some point and nobody closed the item. Nothing to restore; `make check` (+ the new `make gui-smoke`) is the gate.
	*Source: `archive/PLAN-backs.md` remaining.*
- [ ] **Wedge geometry (four triangular wedges)** — `make_set.py:139`, **Deferred Until
	Phase 4** (unconfirmed geometry).
- [ ] **Async web server** (`aiohttp`) replacing the threaded stdlib server — *Future*.
	*Source: `TODO-Backlog.md` §P6.*
- Enhancement ideas (each detailed in `TODO-Backlog.md`):
	- [ ] E1 SBOM generation · [ ] E2 release automation (tag → build → PyPI/GitHub Release)
	- [x] E3 log rotation (opt-in rotating file via `--log-file` / config `log`; level moved to `--log-level`, `--log` kept as alias) · [x] E4 session expiry (per-token TTL via `--session-ttl`, default 4h; expired sessions rejected everywhere, SSE emits `session_expired` & closes) · [x] E5 rate limiting (sliding-window per token/IP, HTTP 429; `/health` & `/operator/*` exempt)
	- [ ] E6 operator runbook · [ ] E7 Dockerfile · [ ] E8 Prometheus `/metrics`
	- [ ] E9 ADR process · [ ] E10 accessibility (keyboard nav, reduced motion, contrast)

## 🔵 Documentation gaps (optional polish)

- [ ] No dedicated **TechDesign section for `backs.py` or `compose.py`** — both now appear
	in the architecture inventory but aren’t described anywhere.
- [ ] Deeper content‑currency of `FlowUseCase/03–04` and the rest of `TechDesign/*` (beyond
	the web‑bridge flow already fixed) has **not** been audited line‑by‑line.

## ⚪ Release / VCS

- [ ] **Push deferred (local-only by choice), and worth reconsidering.** `v0.9.0` and `v0.10.0` annotated tags exist **locally**; nothing has been pushed since `origin/main` sat at `6dc920f`, which as of 2026-12-09 is **~50 commits behind local `main`**. That is roughly two days' work with no second copy anywhere -- the one item here whose downside is not a bug but losing everything. When ready: `git push origin main && git push origin v0.9.0 v0.10.0`.
- [ ] Optional **PyPI publish** once E2 release automation exists.

---

## Recently completed (orientation)
**2026-12-09: v0.10.0 cut** -- animated card backs on the Tk board and a card-back picker in the setup wizard were the headline features; `make gui-smoke` landed alongside them (the repo's first end-to-end run of `main()`), and the backlog was re-checked against the code rather than recited (see *Corrections from measuring* under Phase 3c). `CHANGELOG.md` also had a formatting bug fixed: the `## [0.9.0]` heading had been lost, so all of 0.9.0's entries were filed under Unreleased. · Events bus + unified Tk pump (refactor Phase 3a/b) · **`AppController` extracted to
`pasyans/app.py` with the legacy dual loops deleted outright (Phase 3c, increment 2)** ·
launch `NameError` fix + AST guard ·
card backs (procedural + web serving) · animated‑GIF **web** playback ·
**`--card-backs {pattern,gifs,sources}` replaces ambient image discovery (2026‑12‑06)** — backs are
now `pattern` unless asked, so the old "whatever images were lying around" behaviour no longer makes a
launch's appearance depend on the filesystem; `--no-card-back-images` and the name `random` still work as
aliases. Same day: unreadable files in a back directory are skipped instead of aborting startup, and the
in‑app **Friends** button now actually opens pairing once a bridge is up (it used to be enabled with no
command attached). open‑ended grid sizing derived from supplied cards/images · documentation
currency sweep (badge, feature bullets, runtime‑flag table, architecture tree/deps, plan
statuses) · **v0.9.0** cut. Gate baseline has moved on since that release — see Bucket B for
the current numbers (mypy Success/52 · pytest 287 passed + 1 skipped · coverage ~86%);
the v0.9.0 line above (lint 0 · mypy Success/47 · pytest 240 passed) is historical.

### Phase 3c increments 3–4 — what landed on 2026‑12‑04 (after the section above was written)

- [x] **Shell construction out of `main()`** (`993227b`) — `pasyans/app.py::build_shell()` builds root, theme style, header row, canvas, scrollbars and status bar and returns an immutable `UiShell`; `main()` unpacks it and keeps only callback wiring. Layout proven unchanged by diffing all 51 widgets' geometry/text/font/colour/grid options before and after. Covered by `utils/tests/test_gui_shell.py`, which skips when no display is reachable.
- [x] **Web‑bridge startup out of `main()`** (`483a12a`) — `pasyans/app.py::start_bridge()` owns the construction order (store → server → bus → controller) and returns the four as one `Bridge`. The dead `_bus` global is gone; `start_server` is a default parameter so the wiring is unit‑tested without binding a port. Verified live: `/` answers 200 and `/board` answers `{"error": "session closed"}` until the operator approves a client.
- [x] **Deck/asset prep and CLI modes out of `main()`** (2026‑12‑10) — `app.prepare_deck(parser, args)` returns a `PreparedDeck` bundle (grid, deck size, void cells, slot overrides, sources validation, card size/border, edge matrix, defs, compositor), and `--list-sources` / `--dump-cards` became `format_source_inventory_lines` / `dump_card_faces` beside their existing siblings. Deck prep now lives in a measured module, so total coverage rose 75.68 % → 75.90 % without a single new test being written for it.
- [x] **`run(args)` is the entry point** (`d360657`) — everything after argument parsing sits in `run(args)`, and `main()` is `run(parse_args(build_parser()))`; that keeps `pypasyans = "pasyans4:main"` intact while letting a caller hand in its own namespace. What is left in `pasyans4.py` (1170 lines, not a shim) is the Tk tail — callbacks and the widgets assembled from builders that already live in `pasyans/app.py` — plus the module globals those callbacks resolve by name. Coverage 75.90 %, 488 tests.
