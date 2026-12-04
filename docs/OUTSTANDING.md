# Outstanding Work — PyPasyans

**Version:** 0.9.0
**Last updated:** 2026-12-03
**Status:** Live tracker — compiled at the **v0.9.0** cut. Review and pick from here.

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
	desktop button clicks stay instant. *Source: `PROGRESS-refactor.md` verification note.*
- [ ] **Close the `pasyans4` coverage blind spot.** The gate runs `--cov=pasyans`, so the
	top‑level `pasyans4.py` (GUI + the new `_event_pump`, `_publish_queued_remote_clicks`,
	`_dispatch_commands`, `_apply_command`) is **outside coverage** — currently guarded only
	by the AST entry‑point test and `--self-test`. Add headless unit tests that import
	`pasyans4` (safe without a display, per `test_entrypoint.py`) and drive dispatcher
	ordering + command mapping with stubbed sinks. *Source: audit 2026-12-03.*
	- **Progress (extracted):** `_apply_command` / `_dispatch_commands` now live in
	  `pasyans/pump.py` (typed, unit-tested with stubbed sinks -- dispatcher FIFO ordering +
	  command->action mapping are covered). Remaining: the Tk-only `_event_pump` scheduler
	  and its `*_step` helpers move out under Phase 3c.

## 🟠 Modular refactor (remaining)

- [ ] **Phase 3c — `AppController` encapsulation.** Wrap the `pasyans4` module‑level
	globals (board/model/click state) behind a controller object. Largest remaining refactor
	step; do it **after** the re‑smoke above. *Source: `PLAN-modular…` Phase 3.*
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
