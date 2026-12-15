# Outstanding Work — PyPasyans

**Version:** 0.11.0
**Last updated:** 2026-12-15 (release-checklist round E1-E10 in progress: `/metrics` endpoint, board accessibility, release-artifacts workflow, ADRs, RUNBOOK, and the `pasyans4.py` Tk-tail test suite have landed since `ce650c4`; backlog re-checked against the code -- the wizard was diffed against the live parser and two stale claims here were retired, see below; docs-vs-reality audit pass: `PLAN-backs.md` and `PROGRESS-refactor.md` moved to `docs/archive/`)
**Status:** released as **v0.10.0** (2026‑12‑09, tag `v0.10.0`; previous release **v0.9.0**, 2026‑12‑03) — all gates green. **▶ In progress = Bucket B (Phase 3c, `AppController`)** — increments 2‑13 are landed (controller pump, shell construction, web‑bridge startup, the body panel via `app.build_body()`, floating separator/control‑bar rows, the status bar via `app.build_status_bar()`, canvas embedding via `app.attach_content_to_canvas()`, the window‑close hook, the debug panel via `app.build_debug_panel()`, the session‑lifecycle widgets and the pre‑flight image seams (`build_base_images`, `paint_rotation`, `compose_match_face`), plus five pieces lifted out of `run()`: four on 2026-12-10 -- `build_game_state`, `resolve_backs`, `build_board`, `enable_web_bridge` -- and `run_gui_loop` on 2026-12-11, which took the mainloop and its teardown with it; each with tests it never had). What is actually left there differs from what this file used to claim: `main()` has no nested functions and no pump armings left inline, and the wizard shares no helpers with `pasyans4.py`. The remaining work is measured and sequenced in `PLAN-modular-event-loop-refactor.md` → *Remaining increments*. Landed since the last pass: animated card backs on the Tk board, a card-back picker in the setup wizard, corrupt image files no longer aborting startup (new `pasyans/imageio.py` decode seam, see 🔴), and `make gui-smoke` -- the first thing in this repo that runs `main()` end to end. Then the wrap‑up of Bucket B: dead `global` declarations pruned (`fc7ffb3`), `--list-sources` / `--dump-cards` moved to `pasyans/app.py` (`7aa186c`), deck and asset preparation extracted as `app.prepare_deck` returning a `PreparedDeck` (`b88a026`), and `run(args)` made the entry point with `main()` reduced to parsing argv (`d360657`). **▶ Next = the rest of the Tk tail** — the back half of `run()` (roughly from 1017 down as of `857759c`): the reveal/click/reset closures over shared board state, the bridge hand-off, the show-before-first-draw ordering and the pump wiring; the loading overlay and status-bar wiring have since landed (`app.prepare_board_art`, `app.build_status_bar`). **Tk Tail T1 landed (`ce650c4`, 2026-12-12):** `app.GuiState` (frozen dataclass: model, faces, pimages, slot_images, card_size, mat_border, nat_border) is built in `run()` right after the board and passed explicitly through the whole paint chain -- twelve callbacks including `click_card`, `repaint_after_remote_change` and `_face_pump` no longer read those globals; wiring binds it via lambdas/partials. Remaining slices, each ending green suite + gui-smoke: **T2 landed (`36522bc`, 2026-12-13):** the status/reporting cluster moved onto `GuiState` fields (`seed_var`, `status_msg/revealed/matches`) and `_update_status`/`_debug_dump` became state-taking functions. Remaining slices follow the numbered plan at `.scratch/claude-plan-pasyans4-decomposition.md`: **T3 landed (`792bb9d`):** `save_session(st)` and a shared `sessions_dir` field, plus the first tests for the writer; **T4 landed (`fb07407`, 2026-12-13):** the bridge/app cluster is on `GuiState` -- new defaulted fields (`face_worker`, `waiting_faces`, `loading_overlay`, `status_bar`, `debug_text`, `pairing_store`, `web_server`, `bridge`, `app`, `card_defs`, `compositor`; defaults exist for the headless test fixtures), the construction anchor moved past `enable_web_bridge` so the frozen object carries the live web layer while the bridge's sinks late-bind `gui_state` through lambdas (it cannot exist before the call that hands them out), and `_show_loading`/`_hide_loading`/`_stamp_version`/`_request_face`/`_paint_ready_faces`/`click_card`/`show_match_details`/`_event_pump` now read only through `st`; **T5 landed (`c8319a0`, 2026-12-13):** every module-level GUI global is deleted -- grid dims, frame, canvas bookkeeping (`void_cells`, `slot_images`, `nat_border`), status/debug widgets, the web cluster (`_pairing_store`, `_web_server`, `_bridge`, `_app`) and the face cluster (`_faces`, `_face_worker`, `_waiting_faces`, `_status_msg`) -- along with the `global` block in `run()`. Teardown moved onto state too: `quit_clicked(st)` stops the bridge via `_shutdown_bridge(st)` (idempotent through a new `bridge_stopped` latch field on `GuiState`, not a reset-to-None global), then destroys `st.root` and exits 69; `_arm_signal_handlers(on_quit)` takes the callback instead of hunting a global, and `run_gui_loop(root, pumps, on_quit, on_shutdown)` receives both teardown hooks as arguments. Two new guards pin it down: `test_globals_guard.py` (AST: no module-level binding of any migrated name, no bare reference outside `run()`'s replacement locals) and rewritten teardown tests in `test_entrypoint.py` that verify stop-before-destroy ordering and the SIGTERM path end to end via `make gui-smoke`. Constants (`DECK_SIZE`, `UNSET_CARD`, pump intervals...) deliberately stay module-level. Sequencing lived in PLAN §14 step 5 -- done; the Tk tail (T1-T5) is complete.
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

- [x] **Finish the event‑loop refactor** (`docs/PLAN-modular-event-loop-refactor.md`) -- **COMPLETE 2026‑12‑13.** Done: Phases 0–2, Phase 3a (wizard), Phase 3b (entry point + config/logging), Phase 3c increments 2–8 (AppController pump, shell, body panel, status bar, web bridge, canvas embedding), and the Tk tail T1–T5 (state threading through every callback, then deletion of *all* module-level GUI globals and the `global` block in `run()`; teardown via `GuiState.bridge_stopped`, pinned by `test_globals_guard.py`). The only survivor of the plan is the async (aiohttp) web server, tracked separately under features/backlog as a Future item.
- [x] **Widget fields nobody reads any more** — *resolved 2026‑12‑07* by taking option 1 (drop the field, let the tests find their widgets): `separator`, `reset`, `zero`, `matches`, `quit` and `save` are gone from `BodyWidgets`, and `rule` from `StatusBar`; the widget-tree tests locate them through the `_content` / `_control` / `_separator` / `_rule` helpers in `utils/tests/test_gui_shell.py`. `details` and `friends` stay -- both have real production readers (`set_feature_state` greys them), as does `UiShell.canvas` (`attach_content_to_canvas`). One trap surfaced on the way: `build_body` writes into the shell's single `content_frame`, so rebuilding accumulates widgets inside one frame -- the test helpers deliberately take the newest match. `BodyWidgets.open_session` had already been cleared earlier the same day.
- [x] **Coverage cannot see the entry point.** *Resolved 2026‑12‑15:* `utils/tests/test_pasyans4_tail.py` (37 tests) drives every post‑`main()` callback through an explicit fake `GuiState` — no display needed — taking `pasyans4.py` from 32% to **86%**; what remains uncovered is `_make_gui`/`main` wiring that genuinely needs a real Tk root. The suite earned its keep immediately: it caught a live bug where opening any saved session containing hidden cells died with `TypeError` (`int(None)` on `"card": null` entries), now fixed in `load_session`. Original note kept below for context. `[tool.coverage.run] source = ["pasyans"]`, so `pasyans4.py` — the Tk front end, ~1500 lines — is not measured at all, while everything under `pasyans/` reports honestly (`app.py` 100%). Adding it to `source` would currently report near-zero and hide real progress behind noise. What makes it measurable is being able to call entry-point functions in a test, and the blocker found when trying: most of their state (`root`, `frm`, `model`, `card_defs`, `_seed_var`) exists only as module globals assigned inside `main()`, and `show_match_details` repaints the entire board — it calls `model.find_matches()` and then `show_card_rot()` for every cell, needing `model.rots` plus loaded card images — so a test of the details table turns into a stub farm. Extract image loading and the rotation repaint the way the rest has been extracted, then a handful of entry-point functions become directly testable and coverage can include the file. *(resolved 2026-12-08)* Both halves landed: the image seams moved into `pasyans/app.py` in increment 11 below, and measurement now reaches the entry points -- pytest-cov re-runs each one under `include=` (not `source=`, which silently wins over `include`), gated at ≥20% beside the package's ≥84%; today 27% entry / 88% package TOTAL. What still resists coverage is state that needs a live Tk root or lives inline in `main()`.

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
- [x] **Engine flags the launcher never exposes** -- resolved 2026‑12‑13 for the one that mattered: the wizard now has a **Back seed** field (row under Seed) feeding `--back-seed`; empty keeps the engine's pick-and-print behaviour. `build_argv` validates it like Seed (`ConfigError` on garbage) and `TestBackSeedFlag` pins pass-through. The rest stay terminal-only deliberately: `--config`, `--log`, `--log-back-candidate`, `--session-ttl`, `--no-card-back-images`, `-b`/`-s` are operator knobs, not game-setup choices.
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
 	the slot. Motion and protection are proven, and the look was signed off in person on 2026-12-14:
 	animated backs were GUI-tested and behave as expected.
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

- [x] **Push to GitHub** -- done 2026‑12‑13: `main` pushed to `github.com:woody-woodruff/PyPasyans` (through `fce561a`, closing out ~87 local-only commits; the local `v0.9.0`/`v0.10.0` annotated tags pushed alongside). The deliberate-local era is over -- push after each verified milestone from here on.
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
