# Outstanding Work — PyPasyans

**Version:** 0.9.0
**Last updated:** 2026-12-04
**Status:** released as **v0.9.0** (2026‑12‑03, tag `v0.9.0`) — all four gates green. Bucket A (machine-verifiable refactor: `pasyans/pump.py` mutation/dispatch seam + tests; coverage 78→85%) is done. **▶ In progress = Bucket B (Phase 3c, `AppController`)** — increments 2‑8 are landed (controller pump, shell construction, web‑bridge startup, the body panel via `app.build_body()`, floating separator/control‑bar rows, the status bar via `app.build_status_bar()`, canvas embedding via `app.attach_content_to_canvas()` and the window‑close hook). One slice left: the debug panel. See *Modular refactor → Phase 3c* below.

This is the consolidated “what’s left” list, gathered from `PROGRESS-refactor.md`,
`PLAN-modular-event-loop-refactor.md`, `PLAN-mypy-full-typing.md`, `PLAN-backs.md`,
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
	desktop button clicks stay instant. *Source: `PROGRESS-refactor.md` verification note.* **Confirmed passing by the owner 2026-12-04** (browser click → SSE repaint + desktop clicks instant) — so the Phase 3c prerequisite is met and Bucket B is unblocked.
- [ ] **Close the `pasyans4` coverage blind spot.** The gate runs `--cov=pasyans`, so the
	top‑level `pasyans4.py` (GUI + the new `_event_pump`, `_publish_queued_remote_clicks`,
	`_dispatch_commands`, `_apply_command`) is **outside coverage** — currently guarded only
	by the AST entry‑point test and `--self-test`. Add headless unit tests that import
	`pasyans4` (safe without a display, per `test_entrypoint.py`) and drive dispatcher
	ordering + command mapping with stubbed sinks. *Source: audit 2026-12-03.*
	- **Progress (extracted):** `_apply_command`, `_dispatch_commands` and the browser-click
	  drain (`drain_pairing_clicks`) now live in `pasyans/pump.py` (typed, unit-tested with
	  stubbed sinks -- dispatcher FIFO ordering + command->action mapping are covered).
	  Remaining: the Tk-only `_event_pump` scheduler and its `*_step` helpers (`_poll_remote_changes_step`)
	  move out under **Bucket B / Phase 3c** (see below) -- they mutate GUI state, so they close only via the smoke-checked refactor.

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
	- **Remaining work in this area**, measured rather than guessed: **(a)** `main()` is still ~486 lines but builds no widgets at all now — what is left there is pre-flight (`--asset-dump`, `--dry-run`), arming the pump, signal handlers and bridge shutdown; **(b)** two widget helpers were still built inline in the entry point and are now shared (see increment 10 below); **(c)** dead fields on the shell dataclasses — see the census under "Widget fields" below; **(d)** `pasyans-wizard.py` duplicates four of these helpers instead of importing them; **(e)** annotations, tracked as Phase 5U below.
	- **Increment 10 — board labels and the busy bar** (`1af732b`): `render_label_table` gained a `start_row`, which is what let `show_match_details` hand over its cell-by-cell loop; `app.clear_labels` replaces `zap_labels`; `show_busy` / `clear_busy` take the `StatusBar`. `_show_loading` / `_hide_loading` are two lines each. **This fixed a live bug**: they drove module globals `_progress` / `_status_frame`, and `main()` never assigned `_progress` — it lives on the `StatusBar` now — so every caller dutifully started and stopped an indeterminate bar that was never created, and the busy overlay silently did nothing for card-image generation and deck loading. The status-bar text/count variables stay as module-level aliases because callbacks reach them without a shell handle. New tests pin two rows per pair starting below the cards, that clearing removes only labels and not buttons, and that the busy bar appears with its reason and hides again.
	- **Verification limit worth knowing before you touch this area**: this checkout has no `data/` directory and no `RGTCards.csv` anywhere, so `card_defs` is always `None` here and the details table is never populated. Pressing Details headlessly runs the whole path clean, but pixel-for-pixel equivalence of that table cannot be checked on this machine — only the startup tree can (`utils/ui_snapshot.py`, byte-identical across increments 9 and 10 by stash-and-rerun comparison). Any claim about rendered match details needs a machine with real source images.
	- **Gate baseline at increment 10:** `make check` green · pyflakes/ruff/mypy clean (mypy over 54 source files) · **326 passed / 1 skipped** (was 290 before the extraction series; every increment added tests rather than trading them away).
- [ ] **Phase 5U — finish typing so `disallow_untyped_defs` can be switched on** (full strict typing, `PLAN-mypy…`).
	**The relaxations this item used to describe no longer exist.** `pyproject.toml` carries exactly one mypy override today (`pasyans.compose` → `ignore_missing_imports`, for Pillow), and the global config already sets `check_untyped_defs`, `warn_return_any`, `strict_equality` and `no_implicit_optional`. There are no `disable_error_code` lists for `pasyans4`, `pasyans.wizard` or `pasyans.webserver`, and ruff has no per-file ignores either — that work was finished and this text was never updated. What is left is annotations, measured by running `python3 -m mypy --disallow-untyped-defs`:
	- **Production code is almost there: 18 errors in `pasyans-wizard.py`, 1 in `pasyans4.py`, zero anywhere else** — including `pasyans/webserver.py`, which this section claimed had ~13 untyped defs. Annotating those two files and flipping the flag on for the package is a small, closable increment.
	- The tests hold the rest: **~318 errors across 21 files under `utils/tests/`**, near enough all mechanical `-> None` on test methods (`test_webserver.py` 101, `test_compose_set.py` 46, `test_app_controller.py` 42, `test_gui_shell.py` 37…). Either annotate them in one sweep, or exclude `utils/tests` from the flag on purpose — but decide, and record it here rather than leaving the flag off repo-wide because of them.
	- **7** `# type: ignore` comments remain, all `attr-defined` on attributes bolted onto other people's objects (`httpd._start_time`, `root._pasyans_configured`). Those are honest, not debt.
- [ ] **Wizard should stop rebuilding the shell.** `pasyans-wizard.py` re-implements four helpers that `pasyans/app.py` now owns: its own root+scroll canvas (`run_wizard:104-113` ≈ `build_shell`), a status strip (`:115-121` ≈ `build_status_bar`), a busy bar (`set_busy_on:124-129` ≈ `show_busy`/`clear_busy`) and a label table (`render_label_table:132-141` ≈ the shared one, minus `start_row`). It also keeps its own `_status_msg`/`_progress` globals doing what `StatusBar`'s fields do. Importing the shared builders is the whole job, and it would make the wizard's window behave like the app's for the first time.
- [ ] **Widget fields nobody reads any more** — census done 2026‑12‑04 by counting references outside the definitions and outside `build_*` itself:
	- `UiShell.canvas` is read only by tests (it is handed to `attach_content_to_canvas`, so it stays until that takes the shell instead).
	- `BodyWidgets.open_session` is read by nothing at all — production *or* tests. Its button is built and wired inside `build_body`, so the field is pure weight; delete it.
	- `separator`, `reset`, `zero`, `matches`, `quit`, `save`, `friends` have zero production readers too, but tests use them as handles to click buttons. Two options, not yet chosen: keep them as the documented handle for tests, or drop them and let tests find buttons by walking `control_row`. Trimming without deciding that breaks 20+ assertions, so this needs a decision before code.
	- `StatusBar.rule` is test-only as well.
- [ ] **Coverage cannot see the entry point.** `[tool.coverage.run] source = ["pasyans"]`, so `pasyans4.py` — the Tk front end, ~1500 lines — is not measured at all, while everything under `pasyans/` reports honestly (`app.py` 100%). Adding it to `source` would currently report near-zero and hide real progress behind noise. What makes it measurable is being able to call entry-point functions in a test, and the blocker found when trying: most of their state (`root`, `frm`, `model`, `card_defs`, `_seed_var`) exists only as module globals assigned inside `main()`, and `show_match_details` repaints the entire board — it calls `model.find_matches()` and then `show_card_rot()` for every cell, needing `model.rots` plus loaded card images — so a test of the details table turns into a stub farm. Extract image loading and the rotation repaint the way the rest has been extracted, then a handful of entry-point functions become directly testable and coverage can include the file.

### Small code nits (fold into the next touching change)
- [ ] `webserver.py:20` comment still says “`/events` SSE stream land in Phase 2; `POST /op`
	in Phase 3” — both have shipped. Update wording.
- [ ] `pasyans4.py:639` leftover “dead local assignment” NOTE comment — cosmetic; remove.

## 🟡 Features / product backlog (open)

- [ ] **Animated‑GIF playback on the Tk side** (faces **and** backs). Web‑side animation is
	done; Tk still shows static frames. *Source: `PLAN-backs.md` remaining.*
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

- [ ] **Push deferred (local‑only by choice).** `v0.9.0` annotated tag exists **locally** on
	`6dc920f`. When ready: `git push origin main && git push origin v0.9.0`.
- [ ] Optional **PyPI publish** once E2 release automation exists.

---

## Recently completed (orientation)
Events bus + unified Tk pump (refactor Phase 3a/b) · **`AppController` extracted to
`pasyans/app.py` with the legacy dual loops deleted outright (Phase 3c, increment 2)** ·
launch `NameError` fix + AST guard ·
card backs (procedural + random image discovery + web serving) · animated‑GIF **web**
playback · open‑ended grid sizing derived from supplied cards/images · documentation
currency sweep (badge, feature bullets, runtime‑flag table, architecture tree/deps, plan
statuses) · **v0.9.0** cut. Gate baseline has moved on since that release — see Bucket B for
the current numbers (mypy Success/52 · pytest 287 passed + 1 skipped · coverage ~86%);
the v0.9.0 line above (lint 0 · mypy Success/47 · pytest 240 passed) is historical.

### Phase 3c increments 3–4 — what landed on 2026‑12‑04 (after the section above was written)

- [x] **Shell construction out of `main()`** (`993227b`) — `pasyans/app.py::build_shell()` builds root, theme style, header row, canvas, scrollbars and status bar and returns an immutable `UiShell`; `main()` unpacks it and keeps only callback wiring. Layout proven unchanged by diffing all 51 widgets' geometry/text/font/colour/grid options before and after. Covered by `utils/tests/test_gui_shell.py`, which skips when no display is reachable.
- [x] **Web‑bridge startup out of `main()`** (`483a12a`) — `pasyans/app.py::start_bridge()` owns the construction order (store → server → bus → controller) and returns the four as one `Bridge`. The dead `_bus` global is gone; `start_server` is a default parameter so the wiring is unit‑tested without binding a port. Verified live: `/` answers 200 and `/board` answers `{"error": "session closed"}` until the operator approves a client.
- [ ] **Remaining:** body panel (card grid, control bar, debug text) still built inline in `main()`; `run(args)` is not yet the entry point, so `pasyans4.py` is still ~1570 lines rather than a shim. Coverage 86.23 %, 300 tests.
