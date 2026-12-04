# Outstanding Work — PyPasyans

**Version:** 0.9.0
**Last updated:** 2026-12-04
**Status:** released as **v0.9.0** (2026‑12‑03, tag `v0.9.0`) — all four gates green. Bucket A (machine-verifiable refactor: `pasyans/pump.py` mutation/dispatch seam + tests; coverage 78→85%) is done. **▶ Next up = Bucket B (Phase 3c, `AppController`)** — see the READY-TO-START kickoff under *Modular refactor → Phase 3c* below.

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

- [ ] **Phase 3c — `AppController` encapsulation.** ▶ **READY TO START (fresh session).** Wrap the `pasyans4` module-level globals (board/model/click state) behind a controller object so every global dies. Authoritative spec = `docs/PLAN-modular-event-loop-refactor.md`: §2 *target architecture* (`AppController` lives in a new `pasyans/app.py`; `pasyans4.py` shrinks to a thin shim) and **§10 *monolith teardown map*** (every function group → destination file → risk → suggested order). The mutation seam is already extracted: `pasyans/pump.py` holds `apply_command` / `dispatch` / `drain_pairing_clicks`, so click handling no longer reaches into `pasyans4` globals.
	- **Do NOT attempt blind.** There are no automated GUI tests — each structural step is verified only by a manual smoke test. Commit between steps and run the full cadence every time: `bash lint.sh` · `python -m pytest` · `python -m pasyans --self-test` · then launch the GUI and confirm board render, local click, web-pairing click, reset, undo, save/reload before continuing.
	- **Suggested increments (lowest→highest risk, per §10), one group per commit:** (1) session-persistence glue → `session_store.py` (Low); (2) finish the event-pump loop — relocate `_event_pump` scheduling + `_poll_remote_changes_step` into the package with injected sinks, mirroring `pump.py` (Medium); (3) click orchestration onto model+bus (High); (4) widget/draw code → `ui/widgets.py` (High); (5) `main()`'s ~60-globals setup → `AppController.__init__` last (High).
	- **Gotchas (learned this session):** `RemoteClick` field order is `(token, x, y)` — token FIRST, construct with keywords; `OperatorReply` is `(token, text)` (no coords); `PairingStore.take_clicks() -> list[tuple[int, int]]`. These docs use non-breaking hyphens (U+2011) — match or normalize consistently. Large shell reads truncate mid-file: verify any function body with a targeted `sed -n 'N,Mp'` before editing; never trust a truncated view.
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

Events bus + unified Tk pump (refactor Phase 3a/b) · launch `NameError` fix + AST guard ·
card backs (procedural + random image discovery + web serving) · animated‑GIF **web**
playback · open‑ended grid sizing derived from supplied cards/images · documentation
currency sweep (badge, feature bullets, runtime‑flag table, architecture tree/deps, plan
statuses) · **v0.9.0** cut. Gate baseline: lint 0 · mypy Success/47 · pytest 240 passed ·
self‑test 7/7.
