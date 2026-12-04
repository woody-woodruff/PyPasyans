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
		- **Remaining work on that bullet**: **(a)** widget construction is finished — status bar (5), separators (6), canvas bindings (7), embedding plus close (8), debug panel (9); three functions still touch Tk directly (`_show_loading`, `zap_labels`, `show_match_details` — the details popup, ~79 lines of pure presentation, is the best candidate). **(b)** hand the `mainloop()` call itself over (`AppController.run()`), together with starting the event pump, the signal handlers and shutting the web bridge down; **(c)** build `pasyans-wizard.py`'s shell through the same helpers; **(d)** delete the dead `pasyans/gui.py` shim once nothing references it.
		- **Layering rule L5 was relaxed for this on 2026-12-04** (decided, not open): `tkinter`/`PIL` are allowed in the presentation shell — `pasyans4.py`, `gui_dialogs.py`, `backs.py`, `compose.py`, `deck.py` and now `pasyans/app.py` — which is what lets `build_ui()` live next to `AppController`. The catch that replaces the old blanket ban: `AppController`'s own methods must still never touch a Tk handle, or `utils/tests/test_app.py` can only pass against a live display. Both halves are pinned by `utils/tests/test_layering.py`; keep rendering behind the injected sinks.
	- **Verifying these increments.** Layout has an automated net now: `utils/ui_snapshot.py` boots the real app, stops at `mainloop` and dumps every widget's geometry and options, so a move is proven layout‑neutral by diffing before/after snapshots (`python3 utils/ui_snapshot.py /tmp/before.json --seed 1234 --debug`). Interaction still needs manual smoke: click cells, deal, undo, save/reload, and drive one click through the browser page.
	- **Gate baseline after increment 6:** `make check` green · pyflakes/ruff/mypy clean (mypy strict on 54 source files) · pytest **307 passed / 1 skipped** (+3 subtests) · coverage **86.67%**, `pasyans/app.py` at 100%.
- [ ] **Phase 5U — retire typing/lint relaxations** (full strict typing, `PLAN-mypy…`).
	Still active in `pyproject.toml`:
	- `pasyans.webserver` → `disallow_untyped_defs = false`, `disallow_incomplete_defs = false`
	  - *Attempted & reverted (2026‑12‑03):* not a stale-config flip. Removing it surfaces ~13 untyped defs whose true types are non-obvious (`card_png`/`back_assigner` are **callables**, `slot_images` a **mapping**), and annotating them cascades arg-type errors into `pasyans4.py` + `test_webview.py`. Needs a dedicated typing pass (or the planned webserver rebuild), done against full-file review — not incremental guesses.
	- `pasyans.wizard` → disable `name-defined`, `arg-type`, `misc`
	- `pasyans4` → disable `name-defined`, `attr-defined`, `union-attr`; ruff `BLE001`, `TRY300`, `E402`
	- `pasyans.compose` → `ignore_missing_imports = true` (Pillow — likely permanent)
	Only **4** `# type: ignore` comments remain across the package. *Source: `PLAN-mypy…` Phase 5.*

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
